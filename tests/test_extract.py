"""extract modülü testleri; gerçek ağ isteği yapılmaz, requests.get mock'lanır."""

from datetime import date
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
import requests

from bike_pipeline import extract as ex

BASE_URL = "https://ckan.test"
CSV = b"Zeitstempel_von (UTC),Zeitstempel_bis (UTC),1 | A | Nord\r\n2025-01-01,2025-01-01,\r\n"
HTML = b"<!DOCTYPE html><html>Fehler</html>"


def make_response(content: bytes = b"", status: int = 200, json: Any = None) -> Mock:
    response = Mock(status_code=status, content=content)
    response.json.return_value = json
    if status >= 400:
        response.raise_for_status.side_effect = requests.HTTPError(f"HTTP {status}")
    return response


def resource(year: int, fmt: str = "CSV") -> dict[str, str]:
    return {
        "name": f"Radzaehlstellen_{year}.csv",
        "format": fmt,
        "url": f"{BASE_URL}/{year}.csv",
    }


def target(raw_dir: Path, year: int) -> Path:
    return raw_dir / f"radzaehlstellen_{year}_{date.today():%Y%m%d}.csv"


@pytest.fixture
def sleep(monkeypatch: pytest.MonkeyPatch) -> Mock:
    mock = Mock()
    monkeypatch.setattr(ex.time, "sleep", mock)
    return mock


@pytest.fixture
def http(monkeypatch: pytest.MonkeyPatch, sleep: Mock) -> Mock:
    mock = Mock()
    monkeypatch.setattr(ex.requests, "get", mock)
    return mock


def serve(http: Mock, resources: list[dict[str, str]], files: dict[int, bytes]) -> None:
    """API isteğine kaynak listesini, dosya isteklerine ilgili içeriği döndürür."""

    def fake_get(url: str, **kwargs: Any) -> Mock:
        assert kwargs["timeout"]  # her istekte timeout zorunlu
        if url.endswith("/package_show"):
            return make_response(json={"success": True, "result": {"resources": resources}})
        return make_response(files[int(Path(url).stem)])

    http.side_effect = fake_get


def test_downloads_all_years_unchanged(http: Mock, tmp_path: Path) -> None:
    serve(http, [resource(2025), resource(2026)], {2025: CSV, 2026: CSV})

    paths = ex.extract(BASE_URL, "ds", raw_dir=tmp_path)

    assert paths == [target(tmp_path, 2025), target(tmp_path, 2026)]
    assert all(path.read_bytes() == CSV for path in paths)


def test_html_is_rejected_and_leaves_no_file(
    http: Mock, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    serve(http, [resource(2025)], {2025: HTML})

    with pytest.raises(ex.ExtractError, match="2025"):
        ex.extract(BASE_URL, "ds", raw_dir=tmp_path)

    assert list(tmp_path.iterdir()) == []
    assert "beklenen CSV değil" in caplog.text


def test_empty_resource_list_raises(http: Mock, tmp_path: Path) -> None:
    serve(http, [], {})
    with pytest.raises(ex.ExtractError, match="Uygun CSV kaynağı yok"):
        ex.extract(BASE_URL, "ds", raw_dir=tmp_path)


def test_one_bad_year_does_not_block_others(http: Mock, tmp_path: Path) -> None:
    serve(http, [resource(2025), resource(2026)], {2025: HTML, 2026: CSV})

    with pytest.raises(ex.ExtractError, match=r"\[2025\]"):
        ex.extract(BASE_URL, "ds", raw_dir=tmp_path)

    assert list(tmp_path.iterdir()) == [target(tmp_path, 2026)]


def test_same_day_rerun_overwrites(http: Mock, tmp_path: Path) -> None:
    updated = CSV + b"2025-01-02,2025-01-02,5\r\n"
    for content in (CSV, updated):
        serve(http, [resource(2025)], {2025: content})
        ex.extract(BASE_URL, "ds", raw_dir=tmp_path)

    assert list(tmp_path.iterdir()) == [target(tmp_path, 2025)]
    assert target(tmp_path, 2025).read_bytes() == updated


def test_failed_download_keeps_existing_file(http: Mock, tmp_path: Path) -> None:
    target(tmp_path, 2025).write_bytes(CSV)
    http.side_effect = requests.exceptions.ChunkedEncodingError("yarım")

    with pytest.raises(ex.ExtractError):
        ex.download_csv(2025, f"{BASE_URL}/2025.csv", tmp_path)

    assert list(tmp_path.iterdir()) == [target(tmp_path, 2025)]
    assert target(tmp_path, 2025).read_bytes() == CSV


def test_retries_three_times_with_increasing_wait(http: Mock, sleep: Mock) -> None:
    http.side_effect = requests.ConnectionError("kapalı")

    with pytest.raises(ex.ExtractError, match="3 denemede"):
        ex.get_with_retry(BASE_URL)

    assert http.call_count == 3
    assert [call.args[0] for call in sleep.call_args_list] == [1, 2]


def test_recovers_after_server_error(http: Mock) -> None:
    http.side_effect = [make_response(status=503), make_response(CSV)]
    assert ex.get_with_retry(BASE_URL).content == CSV


def test_client_error_is_not_retried(http: Mock) -> None:
    http.return_value = make_response(status=404)
    with pytest.raises(ex.ExtractError):
        ex.get_with_retry(BASE_URL)
    assert http.call_count == 1


def test_api_success_false_raises(http: Mock) -> None:
    http.return_value = make_response(json={"success": False, "error": "yok"})
    with pytest.raises(ex.ExtractError, match="başarısız cevap"):
        ex.fetch_resources(BASE_URL, "ds")


def test_select_picks_new_year_and_skips_other_resources() -> None:
    resources = [
        resource(2026),
        resource(2027),
        resource(2024, fmt="PDF"),
        {"name": "Standorte Radzählstellen", "format": "CSV", "url": "x"},
    ]
    assert list(ex.select_csv_resources(resources)) == [2026, 2027]


def test_select_filters_years_and_warns_about_missing(caplog: pytest.LogCaptureFixture) -> None:
    selected = ex.select_csv_resources([resource(2025), resource(2026)], [2024, 2026])
    assert list(selected) == [2026]
    assert "2024" in caplog.text


def test_select_raises_when_no_requested_year_exists() -> None:
    with pytest.raises(ex.ExtractError):
        ex.select_csv_resources([resource(2025)], [2019])
