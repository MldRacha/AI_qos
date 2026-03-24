"""Data preprocessing for LSTM QoS model training."""
import numpy as np
import pandas as pd
import pickle
import logging
from typing import Tuple, List, Optional
from pathlib import Path
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import train_test_split

logger = logging.getLogger(__name__)

QOS_FEATURES = ['latency', 'packet_loss', 'throughput', 'jitter']
SEQUENCE_LENGTH = 20


def load_dataset(csv_path: str) -> Optional[pd.DataFrame]:
    """Load QoS dataset from CSV file."""
    path = Path(csv_path)
    if not path.exists():
        logger.error(f"Dataset not found: {csv_path}")
        return None
    df = pd.read_csv(csv_path, parse_dates=['timestamp'])
    df = df.sort_values('timestamp').reset_index(drop=True)
    logger.info(f"Loaded dataset: {len(df)} rows from {csv_path}")
    return df


def clean_dataset(df: pd.DataFrame) -> pd.DataFrame:
    """Clean and validate dataset."""
    original_len = len(df)

    # Drop rows with all NaN features
    df = df.dropna(subset=QOS_FEATURES, how='all')

    # Fill remaining NaN with column medians
    for col in QOS_FEATURES:
        if col in df.columns:
            df[col] = df[col].fillna(df[col].median())

    # Remove physical impossibilities
    df = df[df['latency'] >= 0]
    df = df[df['packet_loss'] >= 0]
    df = df[df['packet_loss'] <= 100]
    df = df[df['throughput'] >= 0]
    df = df[df['jitter'] >= 0]

    # Clip extreme outliers (99.5th percentile)
    for col in QOS_FEATURES:
        if col in df.columns:
            upper = df[col].quantile(0.995)
            df[col] = df[col].clip(upper=upper)

    logger.info(f"Cleaned dataset: {original_len} → {len(df)} rows")
    return df.reset_index(drop=True)


def fit_scaler(df: pd.DataFrame, scaler_save_path: str) -> StandardScaler:
    """Fit and save a StandardScaler on QoS features."""
    scaler = StandardScaler()
    scaler.fit(df[QOS_FEATURES])

    path = Path(scaler_save_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'wb') as f:
        pickle.dump(scaler, f)
    logger.info(f"Scaler saved to {scaler_save_path}")
    return scaler


def build_sequences(
    df: pd.DataFrame,
    scaler: StandardScaler,
    seq_len: int = SEQUENCE_LENGTH
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build (X, y) LSTM sequences from the cleaned dataframe.
    X shape: (samples, seq_len, n_features)
    y shape: (samples, n_features)   — next-step prediction
    """
    scaled = scaler.transform(df[QOS_FEATURES])
    X, y = [], []
    for i in range(len(scaled) - seq_len):
        X.append(scaled[i: i + seq_len])
        y.append(scaled[i + seq_len])
    X = np.array(X, dtype=np.float32)
    y = np.array(y, dtype=np.float32)
    logger.info(f"Built sequences: X={X.shape}, y={y.shape}")
    return X, y


def split_dataset(
    X: np.ndarray,
    y: np.ndarray,
    test_size: float = 0.15,
    val_size: float = 0.15
) -> Tuple:
    """Split dataset into train / validation / test sets."""
    X_train_val, X_test, y_train_val, y_test = train_test_split(
        X, y, test_size=test_size, shuffle=False
    )
    val_fraction = val_size / (1.0 - test_size)
    X_train, X_val, y_train, y_val = train_test_split(
        X_train_val, y_train_val, test_size=val_fraction, shuffle=False
    )
    logger.info(
        f"Split: train={len(X_train)}, val={len(X_val)}, test={len(X_test)}"
    )
    return X_train, X_val, X_test, y_train, y_val, y_test
