# Spec: transform modülü (TASLAK)

## Girdi
- `paths: list[Path]` — `extract()` fonksiyonunun döndürdüğü yollar; her yılın en güncel dosyası
- `data/raw/` klasörü TARANMAZ: aynı yılın farklı günlerde indirilmiş kopyaları birlikte okunursa her sayım birden çok kez sayılır
- Aynı yıl için birden fazla dosya verilirse hata ver
