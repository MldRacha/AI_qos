"""ML training pipeline for LSTM models."""
import os
import logging
from typing import Dict, Any, Optional
from datetime import datetime

import numpy as np
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_squared_error, accuracy_score, precision_score, recall_score

from backend.ml.model_loader import load_serialized_model, runtime_summary

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class LSTMTrainingPipeline:
    """Training pipeline for LSTM QoS prediction model."""
    
    def __init__(self, sequence_length: int = 20, n_features: int = 6):
        self.sequence_length = sequence_length
        self.n_features = n_features
        self.model = None
        self.history = None
    
    def build_model(self, lstm_units: int = 50, dropout_rate: float = 0.2) -> Any:
        """Build LSTM model architecture."""
        try:
            from keras import Sequential
            from keras.layers import LSTM, Dense, Dropout
            
            model = Sequential([
                LSTM(lstm_units, return_sequences=True, 
                     input_shape=(self.sequence_length, self.n_features)),
                Dropout(dropout_rate),
                LSTM(lstm_units, return_sequences=False),
                Dropout(dropout_rate),
                Dense(25),
                Dense(self.n_features)
            ])
            
            model.compile(optimizer='adam', loss='mean_squared_error')
            
            self.model = model
            logger.info(f"Built LSTM model with {lstm_units} units")
            return model
            
        except ImportError:
            logger.error("Keras/TensorFlow runtime not available. Cannot build model.")
            return None
    
    def train(self, X_train: np.ndarray, y_train: np.ndarray,
              X_val: Optional[np.ndarray] = None, y_val: Optional[np.ndarray] = None,
              epochs: int = 50, batch_size: int = 32) -> Dict[str, Any]:
        """Train the LSTM model."""
        if self.model is None:
            self.build_model()
        
        if self.model is None:
            return {"error": "Model not available"}
        
        logger.info(f"Starting training: epochs={epochs}, batch_size={batch_size}")
        
        # Validation split
        if X_val is None or y_val is None:
            X_train, X_val, y_train, y_val = train_test_split(
                X_train, y_train, test_size=0.2, random_state=42
            )
        
        # Train
        history = self.model.fit(
            X_train, y_train,
            validation_data=(X_val, y_val),
            epochs=epochs,
            batch_size=batch_size,
            verbose=1
        )
        
        self.history = history
        
        # Calculate metrics
        y_pred = self.model.predict(X_val)
        mse = mean_squared_error(y_val, y_pred)
        rmse = np.sqrt(mse)
        
        logger.info(f"Training completed. Validation RMSE: {rmse:.4f}")
        
        return {
            'model': self.model,
            'history': history.history,
            'val_rmse': rmse,
            'val_mse': mse,
            'epochs_trained': len(history.history['loss'])
        }
    
    def save_model(self, filepath: str) -> None:
        """Save trained model."""
        if self.model is None:
            logger.error("No model to save")
            return
        
        self.model.save(filepath)
        logger.info(f"Model saved to {filepath}")
    
    def load_model(self, filepath: str) -> Any:
        """Load trained model."""
        try:
            self.model = load_serialized_model(filepath)
            logger.info("Model loaded from %s with %s", filepath, runtime_summary())
            return self.model
        except Exception as e:
            logger.error(f"Failed to load model: {e}")
            return None


class AnomalyDetectionTrainingPipeline:
    """Training pipeline for LSTM anomaly detection model."""
    
    def __init__(self, sequence_length: int = 30, n_features: int = 10):
        self.sequence_length = sequence_length
        self.n_features = n_features
        self.model = None
    
    def build_model(self, lstm_units: int = 64, dropout_rate: float = 0.3) -> Any:
        """Build LSTM model for anomaly detection (binary classification)."""
        try:
            from keras import Sequential
            from keras.layers import LSTM, Dense, Dropout
            
            model = Sequential([
                LSTM(lstm_units, return_sequences=True,
                     input_shape=(self.sequence_length, self.n_features)),
                Dropout(dropout_rate),
                LSTM(lstm_units, return_sequences=False),
                Dropout(dropout_rate),
                Dense(32, activation='relu'),
                Dense(1, activation='sigmoid')  # Binary classification
            ])
            
            model.compile(
                optimizer='adam',
                loss='binary_crossentropy',
                metrics=['accuracy']
            )
            
            self.model = model
            logger.info(f"Built anomaly detection model with {lstm_units} units")
            return model
            
        except ImportError:
            logger.error("Keras/TensorFlow runtime not available. Cannot build model.")
            return None
    
    def train(self, X_train: np.ndarray, y_train: np.ndarray,
              X_val: Optional[np.ndarray] = None, y_val: Optional[np.ndarray] = None,
              epochs: int = 30, batch_size: int = 64) -> Dict[str, Any]:
        """Train the anomaly detection model."""
        if self.model is None:
            self.build_model()
        
        if self.model is None:
            return {"error": "Model not available"}
        
        logger.info(f"Starting anomaly detection training: epochs={epochs}")
        
        # Validation split
        if X_val is None or y_val is None:
            X_train, X_val, y_train, y_val = train_test_split(
                X_train, y_train, test_size=0.2, random_state=42
            )
        
        # Handle class imbalance
        from sklearn.utils.class_weight import compute_class_weight
        classes = np.unique(y_train)
        class_weights = compute_class_weight('balanced', classes=classes, y=y_train)
        class_weight_dict = {i: w for i, w in enumerate(class_weights)}
        
        # Train
        history = self.model.fit(
            X_train, y_train,
            validation_data=(X_val, y_val),
            epochs=epochs,
            batch_size=batch_size,
            class_weight=class_weight_dict,
            verbose=1
        )
        
        # Evaluate
        y_pred = (self.model.predict(X_val) > 0.5).astype(int)
        accuracy = accuracy_score(y_val, y_pred)
        precision = precision_score(y_val, y_pred, zero_division=0)
        recall = recall_score(y_val, y_pred, zero_division=0)
        
        logger.info(f"Training completed. Accuracy: {accuracy:.4f}, Precision: {precision:.4f}, Recall: {recall:.4f}")
        
        return {
            'model': self.model,
            'history': history.history,
            'accuracy': accuracy,
            'precision': precision,
            'recall': recall,
            'epochs_trained': len(history.history['loss'])
        }
    
    def save_model(self, filepath: str) -> None:
        """Save trained model."""
        if self.model is None:
            logger.error("No model to save")
            return
        
        self.model.save(filepath)
        logger.info(f"Model saved to {filepath}")
    
    def load_model(self, filepath: str) -> Any:
        """Load trained model."""
        try:
            self.model = load_serialized_model(filepath)
            logger.info("Model loaded from %s with %s", filepath, runtime_summary())
            return self.model
        except Exception as e:
            logger.error(f"Failed to load model: {e}")
            return None


class ModelTrainer:
    """Main model trainer coordinating QoS and anomaly detection training."""
    
    def __init__(self, models_dir: str = "backend/ml/models"):
        self.models_dir = models_dir
        self.qos_pipeline = LSTMTrainingPipeline()
        self.anomaly_pipeline = AnomalyDetectionTrainingPipeline()
        
        os.makedirs(models_dir, exist_ok=True)
    
    def train_qos_model(self, preprocessed_data: Dict[str, Any]) -> Dict[str, Any]:
        """Train QoS prediction model."""
        logger.info("Starting QoS model training...")
        
        X_train = preprocessed_data['X_train']
        y_train = preprocessed_data['y_train']
        X_test = preprocessed_data['X_test']
        y_test = preprocessed_data['y_test']
        
        # Train
        result = self.qos_pipeline.train(X_train, y_train, X_test, y_test, epochs=50)
        
        # Save
        model_path = os.path.join(self.models_dir, "lstm_qos_model.keras")
        self.qos_pipeline.save_model(model_path)
        
        # Save scaler
        import pickle
        scaler_path = os.path.join(self.models_dir, "qos_scaler.pkl")
        with open(scaler_path, 'wb') as f:
            pickle.dump(preprocessed_data['scaler'], f)
        
        logger.info(f"QoS model saved to {model_path}")
        return result
    
    def train_anomaly_model(self, preprocessed_data: Dict[str, Any]) -> Dict[str, Any]:
        """Train anomaly detection model."""
        logger.info("Starting anomaly detection model training...")
        
        X_train = preprocessed_data['X_train']
        y_train = preprocessed_data['y_train']
        X_test = preprocessed_data.get('X_test')
        y_test = preprocessed_data.get('y_test')
        
        # Train
        result = self.anomaly_pipeline.train(X_train, y_train, X_test, y_test, epochs=30)
        
        # Save
        model_path = os.path.join(self.models_dir, "lstm_anomaly_model.keras")
        self.anomaly_pipeline.save_model(model_path)
        
        # Save scaler
        import pickle
        scaler_path = os.path.join(self.models_dir, "scaler.pkl")
        with open(scaler_path, 'wb') as f:
            pickle.dump(preprocessed_data['scaler'], f)
        
        logger.info(f"Anomaly model saved to {model_path}")
        return result
    
    def get_training_summary(self) -> Dict[str, Any]:
        """Get summary of training status."""
        qos_exists = (
            os.path.exists(os.path.join(self.models_dir, "lstm_qos_model.keras")) or
            os.path.exists(os.path.join(self.models_dir, "lstm_qos_model.h5"))
        )
        anomaly_exists = (
            os.path.exists(os.path.join(self.models_dir, "lstm_anomaly_model.keras")) or
            os.path.exists(os.path.join(self.models_dir, "lstm_anomaly_model.h5"))
        )
        
        return {
            'qos_model_trained': qos_exists,
            'anomaly_model_trained': anomaly_exists,
            'models_directory': self.models_dir,
            'last_updated': datetime.utcnow().isoformat()
        }


# Convenience function
def train_models(qos_data: Dict[str, Any], anomaly_data: Dict[str, Any]) -> Dict[str, Any]:
    """Train both models with preprocessed data."""
    trainer = ModelTrainer()
    
    results = {}
    
    if qos_data:
        results['qos'] = trainer.train_qos_model(qos_data)
    
    if anomaly_data:
        results['anomaly'] = trainer.train_anomaly_model(anomaly_data)
    
    return results
