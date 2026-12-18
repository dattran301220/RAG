from unittest.mock import patch, MagicMock
from app.main import root
from app.api.v1.healthy import check_health


def test_root_endpoint():
    """Kiểm tra endpoint root '/' trả về thông tin chào mừng và docs"""
    data = root()
    assert "message" in data
    assert "docs" in data
    assert "health" in data


@patch("httpx.get")
@patch("redis.Redis")
def test_health_check_endpoint(mock_redis_cls, mock_httpx_get):
    """Kiểm tra endpoint '/api/v1/health' trả về cấu trúc trạng thái dịch vụ"""
    mock_redis = MagicMock()
    mock_redis.ping.return_value = True
    mock_redis_cls.return_value = mock_redis

    mock_res = MagicMock()
    mock_res.status_code = 200
    mock_httpx_get.return_value = mock_res

    mock_db = MagicMock()
    mock_db.execute.return_value = None

    data = check_health(db=mock_db)
    assert "status" in data
    assert "services" in data
    assert "database" in data["services"]
    assert "redis" in data["services"]
    assert "qdrant" in data["services"]
    assert "minio" in data["services"]
