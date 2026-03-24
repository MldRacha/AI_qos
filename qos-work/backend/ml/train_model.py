"""
Train LSTM QoS prediction model.

Pipeline:
  1. Load / generate dataset
  2. Clean & preprocess
  3. Build LSTM sequences
  4. Train model
  5. Evaluate & save .keras + scaler .pkl
"""
import os
import sys
import json
import logging
import argparse
from datetime import datetime
from pathlib import Path

# Allow running as standalone script
PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np

from backend.ml.preprocess import (
    load_dataset, clean_dataset, fit_scaler,
    build_sequences, split_dataset, QOS_FEATURES
)
from backend.ml.dataset_builder import build_from_db, generate_synthetic_dataset

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)

MODELS_DIR = PROJECT_ROOT / "models"
DATA_DIR = PROJECT_ROOT / "backend" / "ml" / "data"
DEFAULT_DATASET = str(DATA_DIR / "qos_dataset.csv")
DEFAULT_MODEL_OUT = str(MODELS_DIR / "lstm_qos_model.keras")
DEFAULT_SCALER_OUT = str(MODELS_DIR / "qos_scaler.pkl")


def build_lstm_model(seq_len: int, n_features: int, lstm_units: int = 64, dropout: float = 0.2):
    """Build stacked LSTM model architecture."""
    try:
        import keras
        from keras import Sequential
        from keras.layers import LSTM, Dense, Dropout, BatchNormalization

        model = Sequential([
            LSTM(lstm_units, return_sequences=True,
                 input_shape=(seq_len, n_features),
                 name="lstm_1"),
            Dropout(dropout),
            BatchNormalization(),
            LSTM(lstm_units // 2, return_sequences=False, name="lstm_2"),
            Dropout(dropout),
            Dense(32, activation='relu'),
            Dense(n_features, name="output"),
        ])
        model.compile(optimizer='adam', loss='mse', metrics=['mae'])
        logger.info(f"Model built: input=({seq_len}, {n_features}), output={n_features}")
        model.summary(print_fn=logger.info)
        return model
    except ImportError as e:
        logger.error(f"Keras/TensorFlow not installed: {e}")
        return None


def train(
    dataset_path: str = DEFAULT_DATASET,
    model_output: str = DEFAULT_MODEL_OUT,
    scaler_output: str = DEFAULT_SCALER_OUT,
    epochs: int = 50,
    batch_size: int = 32,
    seq_len: int = 20,
    lstm_units: int = 64,
    use_synthetic: bool = False,
) -> dict:
    """Full training pipeline. Returns metrics dict."""

    # ── 1. Dataset ──────────────────────────────────────────
    if not Path(dataset_path).exists() or use_synthetic:
        logger.info("Dataset not found or synthetic mode — generating synthetic data.")
        generate_synthetic_dataset(n_rows=5000, output_path=dataset_path)

    df = load_dataset(dataset_path)
    if df is None or len(df) < seq_len + 1:
        raise ValueError("Dataset too small or could not be loaded.")

    # ── 2. Clean ─────────────────────────────────────────────
    df = clean_dataset(df)

    # ── 3. Scaler ────────────────────────────────────────────
    scaler = fit_scaler(df, scaler_output)

    # ── 4. Sequences ─────────────────────────────────────────
    X, y = build_sequences(df, scaler, seq_len=seq_len)
    X_train, X_val, X_test, y_train, y_val, y_test = split_dataset(X, y)

    # ── 5. Build model ───────────────────────────────────────
    model = build_lstm_model(seq_len, len(QOS_FEATURES), lstm_units)
    if model is None:
        raise RuntimeError("Could not build model (TensorFlow/Keras missing).")

    # ── 6. Train ─────────────────────────────────────────────
    try:
        from keras.callbacks import EarlyStopping, ReduceLROnPlateau, ModelCheckpoint

        callbacks = [
            EarlyStopping(monitor='val_loss', patience=8, restore_best_weights=True, verbose=1),
            ReduceLROnPlateau(monitor='val_loss', factor=0.5, patience=4, verbose=1),
        ]
    except ImportError:
        callbacks = []

    history = model.fit(
        X_train, y_train,
        validation_data=(X_val, y_val),
        epochs=epochs,
        batch_size=batch_size,
        callbacks=callbacks,
        verbose=1
    )

    # ── 7. Evaluate ──────────────────────────────────────────
    test_loss, test_mae = model.evaluate(X_test, y_test, verbose=0)
    logger.info(f"Test loss (MSE): {test_loss:.6f} | MAE: {test_mae:.6f}")

    # ── 8. Save ──────────────────────────────────────────────
    Path(model_output).parent.mkdir(parents=True, exist_ok=True)
    model.save(model_output)
    logger.info(f"Model saved → {model_output}")

    # ── 9. Metadata ──────────────────────────────────────────
    meta = {
        "trained_at": datetime.utcnow().isoformat(),
        "dataset_rows": len(df),
        "epochs_run": len(history.history["loss"]),
        "test_mse": round(float(test_loss), 6),
        "test_mae": round(float(test_mae), 6),
        "seq_len": seq_len,
        "features": QOS_FEATURES,
        "model_path": model_output,
        "scaler_path": scaler_output,
    }
    meta_path = Path(model_output).with_suffix(".json")
    meta_path.write_text(json.dumps(meta, indent=2))
    logger.info(f"Metadata saved → {meta_path}")

    return meta


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train LSTM QoS model")
    parser.add_argument("--dataset", default=DEFAULT_DATASET)
    parser.add_argument("--model-out", default=DEFAULT_MODEL_OUT)
    parser.add_argument("--scaler-out", default=DEFAULT_SCALER_OUT)
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--seq-len", type=int, default=20)
    parser.add_argument("--lstm-units", type=int, default=64)
    parser.add_argument("--synthetic", action="store_true",
                        help="Force synthetic dataset generation")
    args = parser.parse_args()

    result = train(
        dataset_path=args.dataset,
        model_output=args.model_out,
        scaler_output=args.scaler_out,
        epochs=args.epochs,
        batch_size=args.batch_size,
        seq_len=args.seq_len,
        lstm_units=args.lstm_units,
        use_synthetic=args.synthetic,
    )
    print("\n=== Training Complete ===")
    for k, v in result.items():
        print(f"  {k}: {v}")
