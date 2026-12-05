import pytest

from backend.search.search_service import normalize_embedding


def test_normalize_embedding_rejects_zero_vector():
    with pytest.raises(ValueError, match="zero vector"):
        normalize_embedding((0.0, 0.0))
