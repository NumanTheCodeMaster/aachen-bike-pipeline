"""Aachen bisiklet sayım CSV'lerini CKAN API üzerinden data/raw/ klasörüne indirir."""

import logging
import os
import re
import sys
import time
import tomllib
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import requests

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = PROJECT_ROOT / "config.toml"
RAW_DIR = PROJECT_ROOT / "data" / "raw"

TIMEOUT_SECONDS = 30
MAX_ATTEMPTS = 3
EXPECTED_HEADER = b"Zeitstempel_von"

# API'deki ad "Radzaehlstellen_2025.csv": büyük harf ve uzantı değişebilir.
RESOURCE_NAME_PATTERN = re.compile(r"radzaehlstellen_(\d{4})(\.csv)?", re.IGNORECASE)

# Geçici olabilecek hatalar; yalnızca bunlarda tekrar denemek anlamlı.
RETRYABLE_ERRORS = (
    requests.ConnectionError,
    requests.Timeout,
    requests.exceptions.ChunkedEncodingError,  # yarıda kesilen indirme
)


class ExtractError(Exception):
    """Extract adımı tamamlanamadı."""


def load_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    """config.toml içindeki [extract] bölümünü döndürür."""
    with path.open("rb") as file:
        return tomllib.load(file)["extract"]


def get_with_retry(url: str, params: dict[str, str] | None = None) -> requests.Response:
    """GET isteği atar; geçici hatalarda artan beklemeyle toplam 3 kez dener."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = requests.get(url, params=params, timeout=TIMEOUT_SECONDS)
            if response.status_code < 500:
                response.raise_for_status()  # 4xx kalıcıdır, tekrar denenmez
                return response
            error = f"HTTP {response.status_code}"
        except RETRYABLE_ERRORS as exc:
            error = str(exc)
        except requests.RequestException as exc:
            raise ExtractError(f"İstek başarısız: {url} ({exc})") from exc

        logger.warning("Deneme %d/%d başarısız: %s (%s)", attempt, MAX_ATTEMPTS, url, error)
        if attempt < MAX_ATTEMPTS:
            time.sleep(2 ** (attempt - 1))  # 1 sn, 2 sn

    raise ExtractError(f"{MAX_ATTEMPTS} denemede cevap alınamadı: {url} ({error})")


def fetch_resources(base_url: str, dataset_id: str) -> list[dict[str, Any]]:
    """Veri setinin güncel kaynak listesini CKAN API'den alır."""
    response = get_with_retry(f"{base_url}/api/3/action/package_show", {"id": dataset_id})
    try:
        payload = response.json()
    except ValueError as exc:
        raise ExtractError("CKAN API geçerli JSON döndürmedi") from exc

    if payload.get("success") is not True:
        raise ExtractError(f"CKAN API başarısız cevap verdi: {payload.get('error')}")
    return payload["result"]["resources"]


def select_csv_resources(
    resources: Sequence[dict[str, Any]], years: Sequence[int] = ()
) -> dict[int, str]:
    """Sayım CSV'lerini seçip {yıl: url} döndürür; `years` boşsa tüm yılları alır."""
    found: dict[int, str] = {}
    for resource in resources:
        match = RESOURCE_NAME_PATTERN.fullmatch(resource.get("name") or "")
        if match and resource.get("format") == "CSV":
            found[int(match.group(1))] = resource["url"]

    selected = {year: url for year, url in sorted(found.items()) if not years or year in years}
    if not selected:
        raise ExtractError(
            f"Uygun CSV kaynağı yok (istenen: {list(years) or 'tümü'}, bulunan: {sorted(found)})"
        )

    missing = sorted(set(years) - set(selected))
    if missing:
        logger.warning("İstenen yıllar kaynakta yok: %s", missing)
    return selected


def validate_csv(path: Path) -> None:
    """İlk satır beklenen başlıkla başlamıyorsa (örn. HTML hata sayfası) reddeder."""
    with path.open("rb") as file:
        first_line = file.readline()
    if not first_line.startswith(EXPECTED_HEADER):
        raise ExtractError(f"İçerik beklenen CSV değil, ilk satır: {first_line[:80]!r}")


def download_csv(year: int, url: str, raw_dir: Path) -> Path:
    """Bir yılın CSV'sini indirir, doğrular ve atomik olarak asıl adına taşır."""
    started = time.monotonic()
    target = raw_dir / f"radzaehlstellen_{year}_{date.today():%Y%m%d}.csv"
    # Aynı klasörde olmalı: os.replace yalnızca aynı dosya sisteminde atomiktir.
    temp = target.with_suffix(".csv.part")

    content = get_with_retry(url).content
    try:
        temp.write_bytes(content)  # ham bayt: encoding/satır sonu değişmez
        validate_csv(temp)
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)

    logger.info(
        "İndirildi: yıl=%d, bayt=%d, süre=%.2f sn, dosya=%s",
        year, len(content), time.monotonic() - started, target.name,
    )
    return target


def extract(
    base_url: str, dataset_id: str, years: Sequence[int] = (), raw_dir: Path = RAW_DIR
) -> list[Path]:
    """Seçilen yılları indirir ve dosya yollarını döndürür."""
    started = time.monotonic()
    selected = select_csv_resources(fetch_resources(base_url, dataset_id), years)
    logger.info(
        "Kaynaklar bulundu: yıllar=%s, süre=%.2f sn", list(selected), time.monotonic() - started
    )

    raw_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    failed: list[int] = []
    for year, url in selected.items():
        # Bir yılın hatası diğerlerini engellemesin; sonda yine de hata verilir.
        try:
            paths.append(download_csv(year, url, raw_dir))
        except ExtractError as exc:
            logger.error("Yıl %d indirilemedi: %s", year, exc)
            failed.append(year)

    if failed:
        raise ExtractError(f"İndirilemeyen yıllar: {failed}")
    return paths


def main() -> int:
    """Komut satırı girişi; başarıda 0, hatada 1 döndürür."""
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    config = load_config()
    try:
        extract(config["base_url"], config["dataset_id"], config.get("years", []))
    except ExtractError as exc:
        logger.error("Extract başarısız: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
