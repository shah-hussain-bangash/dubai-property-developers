"""Local MiniLM question ordering. Output numeric scores, never source text."""

import importlib
import json
import socket
import sys
from pathlib import Path
from unittest.mock import patch


def main() -> None:
    np = importlib.import_module("numpy")
    ort = importlib.import_module("onnxruntime")
    tokenizer_class = importlib.import_module("tokenizers").Tokenizer
    ort.disable_telemetry_events()
    payload = sys.stdin.buffer.read(250001)
    if len(payload) > 250000:
        raise ValueError("Oversized input")
    data = json.loads(payload)
    question, choices = data["question"], data["questions"]
    contexts = data.get("contexts", choices)
    if not isinstance(question, str) or not 3 <= len(question) <= 1000:
        raise ValueError("Invalid question")
    if not isinstance(choices, list) or not 1 <= len(choices) <= 12:
        raise ValueError("Invalid choices")
    if any(not isinstance(text, str) or not 1 <= len(text) <= 1000 for text in choices):
        raise ValueError("Invalid choice")
    if not isinstance(contexts, list) or len(contexts) != len(choices):
        raise ValueError("Invalid contexts")
    if any(not isinstance(text, str) or not 1 <= len(text) <= 1600 for text in contexts):
        raise ValueError("Invalid context")
    model = Path(sys.argv[1])

    def blocked(*args: object, **kwargs: object) -> None:
        raise RuntimeError("Network unavailable in question ranking worker")

    with (
        patch.object(socket.socket, "connect", blocked),
        patch.object(socket.socket, "connect_ex", blocked),
        patch("socket.create_connection", blocked),
    ):
        tokenizer = tokenizer_class.from_file(str(model / "tokenizer.json"))
        tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")  # noqa: S106 -- tokenizer marker, not a credential.
        tokenizer.enable_truncation(max_length=256)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        session = ort.InferenceSession(
            str(model / "model.onnx"), sess_options=options, providers=["CPUExecutionProvider"]
        )
        batch = tokenizer.encode_batch([question, *choices, *contexts])
        arrays = {
            "input_ids": np.asarray([e.ids for e in batch], dtype=np.int64),
            "attention_mask": np.asarray([e.attention_mask for e in batch], dtype=np.int64),
            "token_type_ids": np.asarray([e.type_ids for e in batch], dtype=np.int64),
        }
        hidden = session.run(
            ["last_hidden_state"], {i.name: arrays[i.name] for i in session.get_inputs()}
        )[0]
        if (
            hidden.ndim != 3
            or hidden.shape[0] != 2 * len(choices) + 1
            or not np.all(np.isfinite(hidden))
        ):
            raise ValueError("Invalid model output")
        mask = arrays["attention_mask"][..., None]
        embeddings = (hidden * mask).sum(axis=1) / np.maximum(mask.sum(axis=1), 1)
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
        if not np.all(np.isfinite(norms)) or np.any(norms <= 1e-12):
            raise ValueError("Invalid embeddings")
        embeddings /= norms
        question_scores = embeddings[1 : len(choices) + 1] @ embeddings[0]
        context_scores = embeddings[len(choices) + 1 :] @ embeddings[0]
        similarities = (question_scores + context_scores) / 2
        # Rescale cosine to [0, 1] for transport. These are ordering scores,
        # not probabilities or a statement that a passage answers the draft.
        scores = (np.clip(similarities, -1, 1) + 1) / 2
        print(json.dumps([float(v) for v in scores]))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Question ranking could not finish.", file=sys.stderr)
        sys.exit(1)
