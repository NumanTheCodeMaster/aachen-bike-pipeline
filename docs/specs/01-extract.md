# Spec: extract modülü

**Amaç:** Aachen bisiklet CSV'lerini CKAN API'den bulunan güncel linklerden indirip `data/raw/` klasörüne DEĞİŞTİRMEDEN kaydetmek.

## Girdi
- CKAN base URL: `https://offenedaten.aachen.de` ve veri seti kimliği `radzaehlstellen-der-stadt-aachen` (config'ten, koda gömülü değil)
- `years`: opsiyonel liste; boşsa bulunan tüm yıllar

## Çıktı
- `data/raw/radzaehlstellen_{yıl}_{indirme_tarihi YYYYMMDD}.csv`
- Aynı gün tekrar çalışırsa aynı dosyanın üzerine yazar (idempotent)
- Dönüş: indirilen dosyaların yolları (`list[Path]`)

## Adımlar
1. `GET {base}/api/3/action/package_show?id={dataset_id}`; `success == true` kontrol et
2. `resources` içinden `format == "CSV"` ve adı `radzaehlstellen_YYYY` kalıbına uyanları seç
3. Her birini indir: önce geçici dosyaya, doğrulayınca asıl isme taşı (atomic)
4. Her adımı logla: yıl, bayt, süre

## Edge case'ler
- Link değişmiş → URL saklanmaz, her çalışmada API'den alınır
- API cevap vermiyor → 3 deneme, artan bekleme (backoff), sonra anlamlı hata
- İndirilen içerik CSV değil HTML → ilk satır `Zeitstempel_von` ile başlamıyorsa reddet ve hata logla
- Yarım indirme → geçici dosya sayesinde asıl dosya bozulmaz
- Yeni yıl kaynağı (2027) → isim kalıbıyla otomatik yakalanır
- Hiç CSV kaynağı bulunamadı → hata ver, sessizce boş dönme

## Kısıtlar
- Python 3.11+, `requests`, `pathlib`, `logging`, type hints
- Her HTTP isteğinde `timeout` zorunlu
- `print` yok, `logging` var
- Sabit dosya URL'si yok

## Kabul kriteri
- `python -m bike_pipeline.extract` çalışınca 2025 ve 2026 dosyaları `data/raw/`'a iner
- pytest: (a) HTML dönen bir cevap reddediliyor, (b) kaynak listesi boşsa hata veriliyor — HTTP istekleri mock'lanarak
