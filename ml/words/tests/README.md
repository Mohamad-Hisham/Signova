# Word runtime tests

Run the tests from the repository root with the ML runtime and pytest installed.

```sh
python -m pytest ml/words/tests -q
```

The tests exercise compatibility with the notebook's checkpoint parameter names and the browser segmenter's timing, padding, reset and held signs. They use synthetic landmarks and model weights. The original checkpoint and consented recognition samples are required for trained prediction parity. [Model card](../reports/MODEL_CARD.md)
