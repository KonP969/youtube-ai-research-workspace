import unittest

from backend.services.chunker import TextChunk, chunk_text, determine_chunk_size_tokens


def fake_sentence_splitter(text):
    return [part.strip() for part in text.split("|") if part.strip()]


def fake_token_counter(text):
    return len(text.split())


class ChunkerTests(unittest.TestCase):
    def test_determine_chunk_size_tokens_uses_provider_and_model_defaults(self):
        self.assertEqual(determine_chunk_size_tokens(provider="ollama", model="qwen2.5:7b"), 4000)
        self.assertEqual(determine_chunk_size_tokens(provider="ollama", model="qwen2.5:14b"), 6000)
        self.assertEqual(determine_chunk_size_tokens(provider="groq", model="llama-3.3-70b-versatile"), 12000)

    def test_determine_chunk_size_tokens_honors_env_override(self):
        size = determine_chunk_size_tokens(
            provider="ollama",
            model="qwen2.5:14b",
            env_getter=lambda name: "9000" if name == "CHUNK_SIZE_TOKENS" else None,
        )

        self.assertEqual(size, 9000)

    def test_chunk_text_groups_sentences_without_crossing_limit(self):
        chunks = chunk_text(
            "alpha beta|gamma delta epsilon|zeta eta",
            chunk_size_tokens=4,
            sentence_splitter=fake_sentence_splitter,
            token_counter=fake_token_counter,
        )

        self.assertEqual(
            chunks,
            [
                TextChunk(index=1, text="alpha beta", token_count=2),
                TextChunk(index=2, text="gamma delta epsilon", token_count=3),
                TextChunk(index=3, text="zeta eta", token_count=2),
            ],
        )

    def test_chunk_text_splits_oversized_sentence_by_words(self):
        chunks = chunk_text(
            "one two three four five six",
            chunk_size_tokens=2,
            sentence_splitter=lambda text: [text],
            token_counter=fake_token_counter,
        )

        self.assertEqual(
            chunks,
            [
                TextChunk(index=1, text="one two", token_count=2),
                TextChunk(index=2, text="three four", token_count=2),
                TextChunk(index=3, text="five six", token_count=2),
            ],
        )

    def test_chunk_text_returns_empty_list_for_blank_input(self):
        self.assertEqual(
            chunk_text(
                "   ",
                chunk_size_tokens=5,
                sentence_splitter=fake_sentence_splitter,
                token_counter=fake_token_counter,
            ),
            [],
        )


if __name__ == "__main__":
    unittest.main()
