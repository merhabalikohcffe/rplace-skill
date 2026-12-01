# rplace.live template builder

rplace.live tuvaline bir görseli **renk sadakatiyle** taşımak için plan üreten
bir Manus skill'i. Şablonu 32 renkli resmî palete oturtur, koordinatları
hesaplar, inşa sırasını kurar ve yanında adım adım rehber üretir.

## Neden bot değil?

Sitede her piksel için captcha var, ayrıca Cloudflare ve devtools koruması
devrede. Bunları aşan bir otomatik yerleştirici yazmak, sitenin bot korumasını
atlatmak demek; hesap ve IP banıyla biter. Bu skill onun yerine zor kısmı
çözer: görseli palete oturtmak, koordinatları ve sırayı çıkarmak, ilerlemeyi
takip etmek. Pikselleri insan koyar.

## Kurulum

```bash
pip install -r requirements.txt
```

## Hızlı başlangıç

```bash
# 1) Şablonu analiz et (sol üst köşe 1200,640)
python3 scripts/rp.py analyze art.png --x 1200 --y 640

# 2) Sıradaki 10 pikseli gör
python3 scripts/rp.py next plan.json --count 10

# 3) Yerleştirdiklerini işaretle
python3 scripts/rp.py done plan.json --point 1200,640
python3 scripts/rp.py status plan.json
```

`guide.html` tarayıcıda açılır: tuvalin üzerinde şablonu gösterir, sıradaki
pikseli beyaz çerçeveyle işaretler, tıkladıkça ilerlemeyi kaydeder.

## Tuval bilgileri

| | |
|---|---|
| Boyut | 2000 × 2000 |
| Palet | 32 renk (r/place 2023) |
| Bekleme | 10 sn / piksel |
| İndeks | `y * 2000 + x` |

## Dosyalar

```
SKILL.md              Manus skill tanımı
palette.json          resmî palet + tuval bilgisi
scripts/rp.py         analyze / next / done / status
examples/             örnek şablon ve çıktı
```
