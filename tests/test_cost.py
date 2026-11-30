from cost import token_cost_micro


def test_worked_example():
    b = {"input_tokens": 10_000, "cached_input_tokens": 20_000,
         "output_tokens": 2_000, "reasoning_tokens": 3_000}
    assert token_cost_micro(b) == 16_100


def test_reasoning_is_billed_as_output():
    assert token_cost_micro({"reasoning_tokens": 1_000_000}) == token_cost_micro({"output_tokens": 1_000_000})


def test_cached_input_is_cheaper_than_fresh():
    assert token_cost_micro({"cached_input_tokens": 1_000_000}) < token_cost_micro({"input_tokens": 1_000_000})