"""Approach D (LLM-based detection) scored on the same 46-problem ground truth as the ablation.

The fixture comparison (`experiments.llm_accuracy`) answers "does the LLM recognise each rule's
shape"; this module answers "how does it do on the benchmark the deterministic configurations
were scored on", using the unchanged `experiments.groundtruth.scorer`, so precision, recall and
F1 here are directly comparable with the ablation table.
"""
