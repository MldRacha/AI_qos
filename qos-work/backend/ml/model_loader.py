"""Utilities for loading serialized Keras models with clear compatibility checks."""

from __future__ import annotations

import json
import logging
import os
import zipfile
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


def _major_version(version: Optional[str]) -> Optional[int]:
    """Return the major component of a semantic version string."""
    if not version:
        return None

    token = str(version).split(".", 1)[0]
    try:
        return int(token)
    except (TypeError, ValueError):
        return None


def read_model_metadata(model_path: str | Path) -> Dict[str, Any]:
    """Read metadata from a `.keras` archive when available."""
    path = Path(model_path)
    if not path.exists() or path.suffix != ".keras":
        return {}

    try:
        with zipfile.ZipFile(path, "r") as archive:
            if "metadata.json" not in archive.namelist():
                return {}
            return json.loads(archive.read("metadata.json").decode("utf-8"))
    except Exception as exc:
        logger.warning("Unable to read metadata from %s: %s", path, exc)
        return {}


def get_runtime_versions() -> Dict[str, Optional[str]]:
    """Return the currently installed ML runtime versions."""
    versions: Dict[str, Optional[str]] = {"tensorflow": None, "keras": None}

    try:
        import tensorflow as tf

        versions["tensorflow"] = tf.__version__
    except Exception:
        pass

    try:
        import keras

        versions["keras"] = keras.__version__
    except Exception:
        pass

    return versions


def runtime_summary() -> str:
    """Return a compact human-readable runtime summary."""
    versions = get_runtime_versions()
    return f"tensorflow={versions['tensorflow'] or 'not-installed'}, keras={versions['keras'] or 'not-installed'}"


def load_serialized_model(model_path: str | Path, compile: bool = False) -> Any:
    """Load a Keras model while preferring the modern Keras 3 runtime."""
    path = Path(model_path)
    metadata = read_model_metadata(path)
    saved_keras_version = metadata.get("keras_version")
    saved_major = _major_version(saved_keras_version)
    versions = get_runtime_versions()
    runtime_keras_version = versions.get("keras")
    runtime_keras_major = _major_version(runtime_keras_version)

    if os.getenv("KERAS_BACKEND") not in (None, "", "tensorflow"):
        logger.warning(
            "KERAS_BACKEND=%s may prevent TensorFlow-backed models from loading.",
            os.getenv("KERAS_BACKEND"),
        )
    else:
        os.environ.setdefault("KERAS_BACKEND", "tensorflow")

    if saved_major and runtime_keras_major and saved_major != runtime_keras_major:
        logger.warning(
            "Model %s was saved with Keras %s but the runtime provides Keras %s.",
            path.name,
            saved_keras_version,
            runtime_keras_version,
        )

    if saved_major and saved_major >= 3:
        try:
            import keras

            keras_version = getattr(keras, "__version__", None)
            keras_major = _major_version(keras_version)
            if keras_major and keras_major >= 3:
                logger.info("Loading %s with standalone Keras %s", path.name, keras_version)
                return keras.models.load_model(path, compile=compile)

            raise RuntimeError(
                f"Model {path.name} requires Keras 3, but the runtime provides Keras {keras_version or 'unknown'}."
            )
        except Exception as exc:
            raise RuntimeError(
                "Failed to load a Keras 3 model with the local runtime. "
                f"Model={path.name}, saved_keras={saved_keras_version or 'unknown'}, "
                f"runtime={runtime_summary()}. "
                "Install a Keras 3 compatible stack such as tensorflow==2.19.0 and keras==3.10.0."
            ) from exc

    try:
        import tensorflow as tf

        logger.info("Loading %s with tf.keras from TensorFlow %s", path.name, tf.__version__)
        return tf.keras.models.load_model(str(path), compile=compile)
    except Exception as exc:
        raise RuntimeError(
            "Failed to load the serialized model. "
            f"Model={path.name}, saved_keras={saved_keras_version or 'unknown'}, "
            f"runtime={runtime_summary()}."
        ) from exc
