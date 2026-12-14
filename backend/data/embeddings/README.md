# Embedding model

`model.onnx` and `tokenizer.json` are all-MiniLM-L6-v2 by sentence-transformers, in the 8-bit ONNX
version published as `Xenova/all-MiniLM-L6-v2` (revision `751bff37182d3f1213fa05d7196b954e230abad9`).
Licence: [Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0). Unchanged from the source.

`sections.npz` holds one vector per statutory section. Rebuild it after changing `sections.json`:

    .venv/bin/python scripts/embed_legislation.py

| File | SHA-256 |
|---|---|
| `model.onnx` | `afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1` |
| `tokenizer.json` | `da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0` |
