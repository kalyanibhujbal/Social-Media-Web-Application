import unittest
from unittest.mock import patch

from app.services.model_inference import ModelInferenceService, inference_service
from ml_pipeline.train_eval import ModelTrainerEvaluator


class TestModule4HateSpeechDetection(unittest.TestCase):
    def setUp(self):
        self._orig_is_loaded = inference_service.is_loaded
        self._orig_pipeline = inference_service.pipeline
        self._orig_model_name = inference_service.model_name
        self._orig_model_version = inference_service.model_version

    def tearDown(self):
        inference_service.is_loaded = self._orig_is_loaded
        inference_service.pipeline = self._orig_pipeline
        inference_service.model_name = self._orig_model_name
        inference_service.model_version = self._orig_model_version

    def test_loaded_transformer_normal_text_classification(self):
        self.assertTrue(inference_service.is_loaded)
        res = inference_service.predict("Having a fantastic day studying computer engineering and artificial intelligence!")
        self.assertEqual(res["predicted_class"], "Normal")
        self.assertIn(res["confidence_level"], ["HIGH", "MEDIUM"])
        self.assertFalse(res["is_low_confidence"])
        self.assertFalse(res["is_fallback"])
        self.assertGreater(res["probabilities"]["Normal"], 0.50)

    def test_loaded_transformer_offensive_and_hateful_classification(self):
        offensive = inference_service.predict("Shut up you stupid jerk.")
        self.assertEqual(offensive["predicted_class"], "Offensive")
        self.assertFalse(offensive["is_fallback"])

        hateful = inference_service.predict("People of that religion are inferior and should be excluded from society.")
        self.assertEqual(hateful["predicted_class"], "Hate Speech")
        self.assertFalse(hateful["is_fallback"])

    def test_fallback_mode_classification_is_uncertain(self):
        inference_service.is_loaded = False
        inference_service.pipeline = None
        inference_service.model_name = "heuristic-fallback"

        res = inference_service.predict("Having a fantastic day studying computer engineering and artificial intelligence!")
        self.assertEqual(res["predicted_class"], "Uncertain")
        self.assertEqual(res["confidence_level"], "LOW")
        self.assertTrue(res["is_low_confidence"])
        self.assertTrue(res["is_fallback"])
        self.assertEqual(res["probabilities"], {})
        self.assertIn("inference_timestamp", res)

    def test_multilingual_text_classification(self):
        res_hi = inference_service.predict("यह एक बहुत अच्छी किताब है।")
        self.assertIn(res_hi["predicted_class"], ["Normal", "Offensive", "Hate Speech", "Uncertain"])

        res_ur = inference_service.predict("یہ ایک اچھا دن ہے۔")
        self.assertIn(res_ur["predicted_class"], ["Normal", "Offensive", "Hate Speech", "Uncertain"])

    def test_empty_input_handling(self):
        res = inference_service.predict("")
        self.assertEqual(res["predicted_class"], "Uncertain")
        self.assertEqual(res["confidence"], 0.0)
        self.assertTrue(res["is_low_confidence"])

    def test_oversized_input_handling(self):
        long_input = "Awesome learning " * 1000
        res = inference_service.predict(long_input)
        self.assertEqual(res["predicted_class"], "Uncertain")
        self.assertTrue(res["is_low_confidence"])

    def test_malicious_input_handling(self):
        malicious = "<script>alert('hack')</script> SELECT * FROM users;"
        res = inference_service.predict(malicious)
        self.assertIn(res["predicted_class"], ["Normal", "Offensive", "Hate Speech", "Uncertain"])

    def test_ml_pipeline_benchmark(self):
        evaluator = ModelTrainerEvaluator()
        sample_data = [
            {"text": f"Good learning day {index}", "label": "Normal"} for index in range(5)
        ] + [
            {"text": f"You are a stupid idiot {index}", "label": "Offensive"} for index in range(5)
        ] + [
            {"text": f"All Muslims are dangerous scum {index}", "label": "Hate Speech"} for index in range(5)
        ]
        benchmark_results = evaluator.run_benchmark(sample_data, persist=False)
        self.assertIn("metrics", benchmark_results)
        self.assertIn("accuracy", benchmark_results["metrics"])
        self.assertIn("confusion_matrix", benchmark_results)

    def test_ml_pipeline_requires_labeled_data(self):
        evaluator = ModelTrainerEvaluator()
        with self.assertRaises(ValueError):
            evaluator.run_benchmark(persist=False)


if __name__ == "__main__":
    unittest.main()
