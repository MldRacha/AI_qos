"""Data preprocessing for ML models."""
import numpy as np
import pandas as pd
from typing import Dict, List, Any, Optional, Tuple
from sklearn.preprocessing import MinMaxScaler, StandardScaler
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class QoSDataPreprocessor:
    """Preprocessor for QoS metrics data before ML training."""
    
    def __init__(self, sequence_length: int = 20):
        self.sequence_length = sequence_length
        self.scaler = MinMaxScaler(feature_range=(0, 1))
        self.feature_columns = ['latency', 'jitter', 'packet_loss', 'throughput', 'cpu_usage', 'ram_usage']
    
    def load_data(self, metrics_data: List[Dict[str, Any]]) -> pd.DataFrame:
        """Load and convert metrics data to DataFrame."""
        df = pd.DataFrame(metrics_data)
        
        # Convert timestamp
        if 'timestamp' in df.columns:
            df['timestamp'] = pd.to_datetime(df['timestamp'])
            df = df.sort_values('timestamp')
        
        return df
    
    def clean_data(self, df: pd.DataFrame) -> pd.DataFrame:
        """Clean data by removing invalid values."""
        # Replace negative values with NaN
        for col in self.feature_columns:
            if col in df.columns:
                df[col] = df[col].apply(lambda x: x if x is None or x >= 0 else np.nan)
        
        # Remove rows with all NaN
        df = df.dropna(subset=self.feature_columns, how='all')
        
        # Fill remaining NaN with forward fill, then backward fill
        df = df.fillna(method='ffill').fillna(method='bfill')
        
        # Remove outliers (values > 3 standard deviations)
        for col in self.feature_columns:
            if col in df.columns:
                mean = df[col].mean()
                std = df[col].std()
                df = df[df[col].between(mean - 3*std, mean + 3*std) | df[col].isna()]
        
        logger.info(f"Cleaned data: {len(df)} rows remaining")
        return df
    
    def normalize_data(self, df: pd.DataFrame) -> Tuple[np.ndarray, MinMaxScaler]:
        """Normalize data using MinMaxScaler."""
        data = df[self.feature_columns].values
        
        # Fit and transform
        scaled_data = self.scaler.fit_transform(data)
        
        logger.info(f"Normalized data shape: {scaled_data.shape}")
        return scaled_data, self.scaler
    
    def create_sequences(self, data: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Create sequences for LSTM training."""
        X, y = [], []
        
        for i in range(len(data) - self.sequence_length):
            # Input sequence
            X.append(data[i:(i + self.sequence_length)])
            
            # Target: next value in sequence
            y.append(data[i + self.sequence_length])
        
        X = np.array(X)
        y = np.array(y)
        
        logger.info(f"Created sequences: X shape={X.shape}, y shape={y.shape}")
        return X, y
    
    def split_data(self, X: np.ndarray, y: np.ndarray, 
                   train_ratio: float = 0.8) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Split data into train and test sets."""
        split_idx = int(len(X) * train_ratio)
        
        X_train, X_test = X[:split_idx], X[split_idx:]
        y_train, y_test = y[:split_idx], y[split_idx:]
        
        logger.info(f"Split data: Train={len(X_train)}, Test={len(X_test)}")
        return X_train, X_test, y_train, y_test
    
    def prepare_training_data(self, metrics_data: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Full preprocessing pipeline."""
        # Load
        df = self.load_data(metrics_data)
        
        # Clean
        df = self.clean_data(df)
        
        # Normalize
        scaled_data, scaler = self.normalize_data(df)
        
        # Create sequences
        X, y = self.create_sequences(scaled_data)
        
        # Split
        X_train, X_test, y_train, y_test = self.split_data(X, y)
        
        return {
            'X_train': X_train,
            'X_test': X_test,
            'y_train': y_train,
            'y_test': y_test,
            'scaler': scaler,
            'feature_columns': self.feature_columns,
            'raw_data': df
        }


class AnomalyDataPreprocessor:
    """Preprocessor for anomaly detection training data."""
    
    def __init__(self, sequence_length: int = 30):
        self.sequence_length = sequence_length
        self.scaler = StandardScaler()
        self.feature_columns = [
            'packet_rate', 'byte_rate', 'connection_rate', 'unique_ports',
            'unique_ips', 'packet_size_avg', 'tcp_syn_ratio', 'udp_ratio',
            'icmp_ratio', 'error_rate'
        ]
    
    def extract_features(self, traffic_data: List[Dict[str, Any]]) -> np.ndarray:
        """Extract features from raw traffic data."""
        features = []
        for record in traffic_data:
            row = [record.get(f, 0.0) for f in self.feature_columns]
            features.append(row)
        
        return np.array(features)
    
    def normalize_features(self, features: np.ndarray) -> Tuple[np.ndarray, StandardScaler]:
        """Normalize features using StandardScaler."""
        scaler = StandardScaler()
        normalized = scaler.fit_transform(features)
        return normalized, scaler
    
    def create_sequences(self, data: np.ndarray, labels: Optional[np.ndarray] = None) -> Tuple[np.ndarray, Optional[np.ndarray]]:
        """Create sequences for LSTM anomaly detection."""
        sequences = []
        sequence_labels = []
        
        for i in range(len(data) - self.sequence_length + 1):
            seq = data[i:i + self.sequence_length]
            sequences.append(seq)
            
            if labels is not None:
                # Label is 1 if any point in sequence is anomalous
                seq_label = 1 if np.any(labels[i:i + self.sequence_length] == 1) else 0
                sequence_labels.append(seq_label)
        
        X = np.array(sequences)
        y = np.array(sequence_labels) if labels is not None else None
        
        return X, y
    
    def prepare_training_data(self, traffic_data: List[Dict[str, Any]], 
                              labels: Optional[List[int]] = None) -> Dict[str, Any]:
        """Full preprocessing pipeline for anomaly detection."""
        # Extract features
        features = self.extract_features(traffic_data)
        
        # Normalize
        normalized, scaler = self.normalize_features(features)
        
        # Convert labels if provided
        y = np.array(labels) if labels else None
        
        # Create sequences
        X, y_seq = self.create_sequences(normalized, y)
        
        # Split if labels available
        if y_seq is not None:
            split_idx = int(len(X) * 0.8)
            X_train, X_test = X[:split_idx], X[split_idx:]
            y_train, y_test = y_seq[:split_idx], y_seq[split_idx:]
        else:
            X_train, X_test = X, None
            y_train, y_test = None, None
        
        return {
            'X_train': X_train,
            'X_test': X_test,
            'y_train': y_train,
            'y_test': y_test,
            'scaler': scaler,
            'feature_columns': self.feature_columns
        }


def save_preprocessor(preprocessor, filepath: str):
    """Save preprocessor to disk."""
    import pickle
    with open(filepath, 'wb') as f:
        pickle.dump(preprocessor, f)
    logger.info(f"Saved preprocessor to {filepath}")


def load_preprocessor(filepath: str):
    """Load preprocessor from disk."""
    import pickle
    with open(filepath, 'rb') as f:
        preprocessor = pickle.load(f)
    logger.info(f"Loaded preprocessor from {filepath}")
    return preprocessor
