import numpy as np
import pytest

from structured_llm.steer import diff_vector, edit_start, positions, random_like, run_name, tapped

PROMPT = "<|im_start|>user\nQ<|im_end|>\n<think>\nStep 1: A.\nCalc: 48/2=25\n"


def test_edit_start_points_at_the_changed_calc_line():
    assert PROMPT[edit_start(PROMPT):] == "Calc: 48/2=25\n"
    assert edit_start("Calc: 1+1=3") == 0


def test_tapped_applies_fn_to_the_layer_output_and_restores_it():
    layers = [lambda x: x + 1, lambda x: x * 2]
    original = list(layers)
    with tapped(layers, {1: lambda h: h + 10}):
        assert layers[0](1) == 2
        assert layers[1](3) == 16
    assert layers == original


def test_tapped_restores_layers_after_an_error():
    layers = [lambda x: x]
    original = layers[0]
    with pytest.raises(RuntimeError), tapped(layers, {0: lambda h: h}):
        raise RuntimeError
    assert layers[0] is original


def test_diff_vector_is_the_difference_of_means():
    cf = [np.array([1.0, 2.0]), np.array([3.0, 4.0])]
    plain = [np.array([0.0, 0.0]), np.array([2.0, 2.0])]
    assert np.allclose(diff_vector(cf, plain), [1.0, 2.0])


def test_random_like_keeps_the_norm_and_changes_the_direction():
    vector = np.array([3.0, 4.0, 0.0, 0.0])
    control = random_like(vector, seed=0)
    assert np.isclose(np.linalg.norm(control), 5.0)
    assert abs(control @ vector) / 25.0 < 0.99
    assert np.allclose(control, random_like(vector, seed=0))


def test_run_name_keeps_control_seeds_distinct():
    assert run_name(18, 1.0, control=False, seed=0) == "diff_L18_a1"
    names = {run_name(18, 1.0, control=True, seed=s) for s in range(5)}
    assert len(names) == 5
    assert "random_s0_L18_a1" in names and "random_s4_L18_a1" in names


@pytest.mark.parametrize("n_tokens, start", [(40, 30), (12, 0), (5, 4)])
def test_positions_are_valid_token_indices(n_tokens, start):
    picked = positions(n_tokens, start)
    assert len(picked) > 0
    assert all(0 <= index < n_tokens for index in picked)


def _fake_run(tmp_path, monkeypatch):
    import json

    from structured_llm import steer

    ids = {"a": "dev", "b": "heldout_tail", "c": "valid"}
    (tmp_path / "tuned.jsonl").write_text("".join(json.dumps({"id": i, "question": "Q"}) + "\n" for i in ids))
    data = tmp_path / "data.jsonl"
    data.write_text("".join(json.dumps({"id": i, "split": s}) + "\n" for i, s in ids.items()))
    monkeypatch.setattr(steer, "plan_for", lambda mode, source: ({"prefix": ""}, None))
    monkeypatch.setattr(steer, "prompt_for", lambda mode, question: "")
    return steer, data


def test_edited_prompts_keeps_only_the_requested_splits(tmp_path, monkeypatch):
    steer, data = _fake_run(tmp_path, monkeypatch)

    def got(splits):
        return [s["id"] for s, _, _ in steer.edited_prompts(tmp_path, splits, data)]

    assert got(["heldout_tail"]) == ["b"]
    assert got(["dev", "valid"]) == ["a", "c"]
    assert got(None) == ["a", "b", "c"]


def test_extract_and_measure_splits_do_not_overlap(tmp_path, monkeypatch):
    steer, data = _fake_run(tmp_path, monkeypatch)
    pull = {s["id"] for s, _, _ in steer.edited_prompts(tmp_path, ["heldout_tail"], data)}
    push = {s["id"] for s, _, _ in steer.edited_prompts(tmp_path, ["dev", "valid"], data)}
    assert pull and push and not pull & push


def test_splits_without_data_is_an_error(tmp_path, monkeypatch):
    steer, _ = _fake_run(tmp_path, monkeypatch)
    with pytest.raises(ValueError):
        list(steer.edited_prompts(tmp_path, ["dev"], None))


def test_shifter_adds_from_start_in_one_pass_and_in_decode_steps():
    mx = pytest.importorskip("mlx.core")
    from structured_llm.steer import Shifter

    shifter = Shifter(mx.array([1.0, 2.0]))
    shifter.reset(3)
    out = shifter(mx.zeros((1, 5, 2)))  # prefill of 5 tokens, positions 0-4
    assert np.array(out[0, :, 0]).tolist() == [0, 0, 0, 1, 1]
    out = shifter(mx.zeros((1, 1, 2)))  # first decode token, position 5
    assert np.array(out[0, 0]).tolist() == [1, 2]


def test_shifter_is_the_same_when_the_prompt_is_fed_in_chunks():
    mx = pytest.importorskip("mlx.core")
    from structured_llm.steer import Shifter

    whole = Shifter(mx.array([1.0]))
    whole.reset(3)
    a = np.array(whole(mx.zeros((1, 6, 1))))[0, :, 0]
    chunked = Shifter(mx.array([1.0]))
    chunked.reset(3)
    b = np.concatenate([np.array(chunked(mx.zeros((1, n, 1))))[0, :, 0] for n in (2, 3, 1)])
    assert a.tolist() == b.tolist() == [0, 0, 0, 1, 1, 1]


def test_shifter_reset_starts_counting_again_for_the_next_prompt():
    mx = pytest.importorskip("mlx.core")
    from structured_llm.steer import Shifter

    shifter = Shifter(mx.array([1.0]))
    shifter.reset(1)
    shifter(mx.zeros((1, 4, 1)))
    shifter.reset(2)
    out = shifter(mx.zeros((1, 3, 1)))
    assert np.array(out)[0, :, 0].tolist() == [0, 0, 1]


def test_shifter_with_alpha_zero_changes_nothing():
    mx = pytest.importorskip("mlx.core")
    from structured_llm.steer import Shifter

    shifter = Shifter(mx.array([0.0, 0.0]))
    shifter.reset(0)
    x = mx.ones((1, 4, 2))
    assert np.array_equal(np.array(shifter(x)), np.array(x))
