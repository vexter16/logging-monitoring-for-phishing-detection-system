"""Unit tests for URL feature extraction, PSI drift detection, and training pipeline."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from features import URLFeatureExtractor, compute_psi
from train import train_and_evaluate


class PhishingPipelineTests(unittest.TestCase):
    def test_feature_extractor_shape_and_signals(self):
        extractor = URLFeatureExtractor()
        urls = [
            "https://www.google.com/search?q=test",
            "http://192.168.0.1/secure-bank-login/verify@account.php",
        ]
        feats = extractor.transform(urls)
        self.assertEqual(feats.shape, (2, len(URLFeatureExtractor.FEATURE_NAMES)))
        # First URL is HTTPS, no IP, no '@'
        self.assertEqual(feats[0, 9], 1.0)
        self.assertEqual(feats[0, 13], 0.0)
        self.assertEqual(feats[0, 5], 0.0)
        # Second URL is HTTP, has IP, has '@', has suspicious tokens
        self.assertEqual(feats[1, 9], 0.0)
        self.assertEqual(feats[1, 13], 1.0)
        self.assertEqual(feats[1, 5], 1.0)
        self.assertGreaterEqual(feats[1, 15], 2.0)

    def test_psi_low_for_identical_distribution_and_high_for_shift(self):
        rng = np.random.default_rng(42)
        ref = rng.beta(1.5, 5.0, size=1000)
        same = rng.beta(1.5, 5.0, size=1000)
        shifted = rng.beta(5.0, 1.5, size=1000)

        psi_same = compute_psi(ref, same)
        psi_shifted = compute_psi(ref, shifted)

        self.assertLess(psi_same, 0.10)
        self.assertGreater(psi_shifted, 0.25)

    def test_training_pipeline_on_real_dataset_sample(self):
        data_file = Path("urldata.csv")
        if not data_file.exists():
            self.skipTest("urldata.csv not present")
        with tempfile.TemporaryDirectory() as tmpdir:
            metrics = train_and_evaluate(
                data_path=str(data_file),
                artifact_dir=tmpdir,
                sample_size=2000,
            )
            self.assertGreater(metrics["f1_score"], 0.85)
            self.assertGreater(metrics["roc_auc"], 0.90)
            self.assertTrue((Path(tmpdir) / "phishing_model.joblib").exists())
            self.assertTrue((Path(tmpdir) / "reference_probs.npy").exists())


if __name__ == "__main__":
    unittest.main()
