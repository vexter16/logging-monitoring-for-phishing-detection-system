"""Shared lexical URL feature extraction and Population Stability Index (PSI) drift computation."""

import math
import re
from collections import Counter
from urllib.parse import urlparse

import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin

IP_REGEX = re.compile(r"(?:\d{1,3}\.){3}\d{1,3}")
SUSPICIOUS_TOKENS = (
    "login",
    "signin",
    "verify",
    "account",
    "update",
    "secure",
    "banking",
    "confirm",
    "paypal",
    "webscr",
)


def _shannon_entropy(text: str) -> float:
    if not text:
        return 0.0
    counts = Counter(text)
    length = len(text)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


class URLFeatureExtractor(BaseEstimator, TransformerMixin):
    """Extract 15 lexical and structural features from raw URL strings."""

    FEATURE_NAMES = [
        "url_length",
        "hostname_length",
        "path_length",
        "dot_count",
        "hyphen_count",
        "at_symbol",
        "question_count",
        "equal_count",
        "slash_count",
        "is_https",
        "digit_count",
        "digit_ratio",
        "special_char_count",
        "has_ip_address",
        "url_entropy",
        "suspicious_token_count",
    ]

    def fit(self, X, y=None):
        return self

    def transform(self, X, y=None):
        return np.asarray([self._extract_features(url) for url in X], dtype=np.float32)

    @staticmethod
    def _extract_features(url: str) -> list:
        raw = str(url).strip()
        normalized = raw if "://" in raw else f"http://{raw}"
        parsed = urlparse(normalized)
        lower = raw.lower()
        length = len(raw)
        digits = sum(c.isdigit() for c in raw)
        specials = sum(not c.isalnum() for c in raw)
        return [
            length,
            len(parsed.netloc),
            len(parsed.path),
            raw.count("."),
            raw.count("-"),
            1 if "@" in raw else 0,
            raw.count("?"),
            raw.count("="),
            raw.count("/"),
            1 if lower.startswith("https://") else 0,
            digits,
            digits / length if length > 0 else 0.0,
            specials,
            1 if IP_REGEX.search(parsed.netloc) else 0,
            _shannon_entropy(raw),
            sum(1 for tok in SUSPICIOUS_TOKENS if tok in lower),
        ]


def compute_psi(expected: np.ndarray, actual: np.ndarray, bins: int = 10, eps: float = 1e-6) -> float:
    """
    Compute Population Stability Index (PSI) between reference and live probability distributions.

    Interpretation:
      PSI < 0.10  -> No significant drift
      0.10 - 0.25 -> Moderate drift (monitor)
      PSI >= 0.25 -> Significant concept/covariate drift (retrain)
    """
    expected = np.asarray(expected, dtype=np.float64)
    actual = np.asarray(actual, dtype=np.float64)
    if expected.size == 0 or actual.size == 0:
        return 0.0

    bin_edges = np.linspace(0.0, 1.0, bins + 1)
    exp_counts, _ = np.histogram(expected, bins=bin_edges)
    act_counts, _ = np.histogram(actual, bins=bin_edges)

    exp_pct = np.clip(exp_counts / expected.size, eps, None)
    act_pct = np.clip(act_counts / actual.size, eps, None)

    psi = float(np.sum((act_pct - exp_pct) * np.log(act_pct / exp_pct)))
    return max(0.0, psi)
