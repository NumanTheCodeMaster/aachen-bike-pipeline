# Aachen bisiklet sayım pipeline'ı

Kişisel portföy projesi (Data Engineering). Veri: Stadt Aachen "Radzählstellen" açık verisi (DL-DE Zero), CKAN API: https://offenedaten.aachen.de

## Çalışma kuralı
Numan spec yazar, Claude Code kodu üretir, Numan çalıştırır, test eder ve her dosyayı açıklayabilmelidir.
- Sadece verilen spec'in kapsamını uygula; spec'te olmayan özellik ekleme.
- Kodu küçük, okunabilir fonksiyonlara böl; önemli kararları kısa yorumlarla gerekçelendir.
- Her modülün yanında pytest testleri yaz.

## Kurallar
- Python 3.11+, type hints, `logging` (print yok), `pathlib`.
- Her HTTP isteğinde timeout. Sırlar/şifreler koda yazılmaz (.env).
- Ham veri (`data/raw/`) asla değiştirilmez. `data/` git'e eklenmez.
- Boş sayım hücresi 0 değil NULL/None'dır.

## Yapı
- `docs/erd.dbml` — veritabanı tasarımı (3 tablo: sayaclar, yonler, sayimlar)
- `docs/specs/` — her modülün spec'i (01-extract.md, ...)
- `src/bike_pipeline/` — kod; `tests/` — testler
