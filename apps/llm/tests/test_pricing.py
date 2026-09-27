from decimal import Decimal

import pytest

from apps.llm.pricing import MODEL_IDS, TokenUsage, cost_usd, model_id
from apps.llm.tokens import estimate_cost_usd, estimate_tokens

M = 1_000_000


def test_alias_a_model_id():
    assert MODEL_IDS == {"haiku": "claude-haiku-4-5", "sonnet": "claude-sonnet-5"}
    assert model_id("sonnet") == "claude-sonnet-5"
    with pytest.raises(ValueError):
        model_id("opus")


@pytest.mark.parametrize(
    "alias, inp, out",
    [("haiku", Decimal("1"), Decimal("5")), ("sonnet", Decimal("2"), Decimal("10"))],
)
def test_precio_por_millon(alias, inp, out):
    assert cost_usd(alias, TokenUsage(input_tokens=M)) == inp
    assert cost_usd(alias, TokenUsage(output_tokens=M)) == out
    assert cost_usd(alias, TokenUsage(input_tokens=M, output_tokens=M)) == inp + out


def test_costo_haiku_llamada_chica():
    # 1200 in * 1/M + 80 out * 5/M = 0,0012 + 0,0004
    assert cost_usd("haiku", TokenUsage(1200, 80)) == Decimal("0.001600")


def test_costo_sonnet_llamada_chica():
    # 1200 in * 2/M + 80 out * 10/M = 0,0024 + 0,0008
    assert cost_usd("sonnet", TokenUsage(1200, 80)) == Decimal("0.003200")


def test_batch_cobra_la_mitad():
    usage = TokenUsage(input_tokens=M, output_tokens=M)
    assert cost_usd("haiku", usage, batch=True) == Decimal("3")
    assert cost_usd("sonnet", usage, batch=True) == Decimal("6")
    assert cost_usd("haiku", TokenUsage(1200, 80), batch=True) == Decimal("0.000800")


def test_cache_write_1_25x_y_read_0_1x():
    assert cost_usd("haiku", TokenUsage(cache_write_tokens=M)) == Decimal("1.25")
    assert cost_usd("haiku", TokenUsage(cache_read_tokens=M)) == Decimal("0.1")
    assert cost_usd("sonnet", TokenUsage(cache_write_tokens=M)) == Decimal("2.5")
    assert cost_usd("sonnet", TokenUsage(cache_read_tokens=M)) == Decimal("0.2")
    # combinado + batch
    usage = TokenUsage(input_tokens=100, output_tokens=50, cache_write_tokens=2000, cache_read_tokens=10000)
    # 100*1 + 50*5 + 2000*1.25 + 10000*0.1 = 100 + 250 + 2500 + 1000 = 3850 / M
    assert cost_usd("haiku", usage) == Decimal("0.003850")
    assert cost_usd("haiku", usage, batch=True) == Decimal("0.001925")


def test_usage_con_campos_de_cache_none():
    class U:
        input_tokens = 10
        output_tokens = 5
        cache_creation_input_tokens = None
        cache_read_input_tokens = None

    assert TokenUsage.from_usage(U()) == TokenUsage(10, 5, 0, 0)
    assert TokenUsage.from_usage({"input_tokens": 3, "cache_read_input_tokens": 7}) == TokenUsage(3, 0, 0, 7)


def test_estimacion_sobreestima_y_cuenta_max_tokens():
    prompt = "a" * 3000
    assert estimate_tokens(prompt) >= 1000
    assert estimate_tokens("") == 0
    est = estimate_cost_usd("haiku", prompt, max_tokens=1024)
    # al menos: 1000 in * 1/M + 1024 out * 5/M
    assert est >= Decimal("0.006120")
    assert estimate_cost_usd("sonnet", prompt, max_tokens=1024) > est
    assert estimate_cost_usd("haiku", prompt, max_tokens=1024, system="s" * 300) > est
    lote = estimate_cost_usd("haiku", [prompt, prompt], max_tokens=1024, batch=True)
    assert lote == est  # 2 requests a mitad de precio
