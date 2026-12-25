def test_one_answer_cannot_block_the_model_for_minutes():
    """Version 11: the longest possible answer is limited, also when an attacker asks for the whole system prompt."""
    from app.config import Settings
    from app.llm.providers import get_chat_model

    assert get_chat_model(Settings()).num_predict == Settings().llm_max_output_tokens <= 1000
