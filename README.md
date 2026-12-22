# Crypto Arbitrage

11 kripto borsasından canlı fiyat okuyup iki tür arbitraj fırsatını gösteren site ve tarayıcı (ccoinarbitrage.com).

- **Spatial (borsalar arası):** Bir coini en ucuz borsada al, en pahalı borsada sat. Her coin için en iyi borsa çifti, iki tarafın taker komisyonu düşülmüş olarak listelenir.
- **Triangular (üçgen):** Tek borsada üç işlemle başladığın coine geri dön, örneğin USDT → BTC → ETH → USDT. Her borsadaki tüm üçlü döngüler, üç komisyon düşülerek taranır.

**Sadece okur.** Borsaların herkese açık API'lerini kullanır. API anahtarı, hesap veya şifre istemez, alım satım yapmaz.

## Çalıştırma

Python 3.10 veya üstü gerekir.

```bash
pip install -r requirements.txt
python -m arbitrage serve
```

Tarayıcıda `http://127.0.0.1:8000` adresini aç. İlk tarama yaklaşık 30 saniye sürer, çünkü borsaların market listeleri yükleniyor. Sonraki turlar birkaç saniyede biter ve 15 saniyede bir tekrarlanır.

| Komut | Ne yapar |
|---|---|
| `python -m arbitrage once` | Bir kez tarar, en iyi sonuçları terminale yazar, JSON dosyalarını günceller |
| `python -m arbitrage run` | Sürekli tarar ve `web/data/*.json` dosyalarını güncel tutar. Web sunucusu açmaz |
| `python -m arbitrage serve` | Sürekli tarar ve siteyi yerelde yayınlar |

Ayarlar:

| Seçenek | Varsayılan | Açıklama |
|---|---|---|
| `--exchanges` | binance,okx,bybit,kucoin,gate,htx,bitget,mexc,bingx,kraken,bitfinex,xt,cryptocom,deepcoin,btcturk | ccxt borsa kimlikleri, virgülle ayrılır |
| `--min-volume` | 50000 | Bir marketin hesaba katılması için gereken 24 saatlik USD hacmi |
| `--fee binance=0.00075` | borsanın standart taker ücreti | Kendi komisyon oranın (VIP, BNB indirimi). Birden fazla kez verilebilir |
| `--interval` | 15 | İki tarama arasındaki saniye (`run` ve `serve`) |
| `--out` | `web/data` | JSON dosyalarının yazılacağı klasör |
| `--host`, `--port` | 127.0.0.1, 8000 | Sadece `serve` için |

## Hesaplama

```
Spatial:  brüt = satış borsasının bid'i / alış borsasının ask'i − 1
          net  = bid × (1 − alış komisyonu) × (1 − satış komisyonu) / ask − 1

Üçgen:    her adımda alırken ask, satarken bid kullanılır; her adımdan taker komisyonu düşülür
          net  = üç adımın kur çarpımı − 1
```

- Eski sürüm *son işlem fiyatı* kullanıyordu. Bu yüzden alış-satış farkı yüzünden aslında var olmayan fırsatlar görünüyordu. Yeni sürüm gerçekten işlem yapılabilecek bid ve ask fiyatlarını kullanıyor.
- Çekim ve ağ ücretleri dahil değildir, çünkü coine ve seçilen ağa göre değişir.
- 24 saatlik hacmi düşük marketler kullanılmaz.
- Fiyatı diğer borsaların medyanından %25'ten fazla sapan borsa, büyük ihtimalle aynı sembolü kullanan farklı bir token olduğu için dışarıda bırakılır.
- BTC3L, ETH5S gibi kaldıraçlı tokenlar ve OKX'in hisse tokenları (XNFLX, XTQQQ gibi) spatial tablosuna girmez. Aynı isim her borsada farklı bir ürün olabildiği için fiyatları karşılaştırılamaz.
- %15'in üzerindeki spatial farkları ve %3'ün üzerindeki üçgen kârları "şüpheli" olarak işaretlenir. Bu kadar büyük farklar genelde çekimlerin kapalı olduğunu ya da piyasanın durduğunu gösterir.

## Borsalar

Varsayılan 15 borsa: Binance, OKX, Bybit, KuCoin, Gate, HTX, Bitget, MEXC, BingX, Kraken, Bitfinex, XT, Crypto.com, Deepcoin, BtcTurk.

- **BtcTurk** komisyonları ccxt'de güncel olmadığı için [resmi tablodan](https://kripto.btcturk.com/en/help/fees) alınır (Aralık 2026, 1. seviye): USDT çiftleri %0.10 maker / %0.14 taker, TRY çiftleri %0.12 / %0.24. Değişirse `arbitrage/exchanges.py` içindeki `PUBLISHED_FEES` güncellenmelidir.
- **XT** komisyonunu bildirmediği için varsayılan %0.2 kullanılır.
- **Deepcoin** sadece USDT çiftleri listelediği için üçgen döngüsü yoktur.
- **Denenip eklenmeyenler:** WEEX ve BigONE (hacim yüksek görünüyor ama birçok emir defteri neredeyse boş), Coinbase, WhiteBIT, LBank ve Toobit (ccxt ile API anahtarı olmadan toplu alış/satış fiyatı alınamıyor).
- Kendi komisyonun farklıysa `--fee btcturk=0.001` gibi verebilirsin.

## Üçgen arbitrajda komisyon

Üçgen döngüsünde üç işlem yapılır ve her birinde komisyon ödenir. Komisyonsuz fark çoğu zaman %0.01–0.3 arasındadır, yani sonucu asıl belirleyen senin ödediğin komisyondur.

- **Break-even fee** sütunu: Üç işlemde de aynı komisyonu ödediğinde döngünün zarar etmediği en yüksek komisyon. Formül: `1 − (komisyonsuz kur)^(−1/3)`. Senin komisyonun bunun altındaysa döngü kârlıdır. Komisyonsuz bile zarar eden döngülerde "never" yazar.
- **Fees** seçicisi:
  - **Exchange taker fee:** Borsanın her market için açıkladığı taker komisyonu. Varsayılan budur. Komisyonsuz marketler (örneğin MEXC'deki bazı USDC çiftleri) %0 olarak sayılır.
  - **My fee per trade:** Kendi komisyonunu yazarsın (BNB indirimi, VIP seviyesi). Seçimin tarayıcıda saklanır.
  - **First trade as maker:** İlk işlem kendi tarafındaki en iyi fiyattan limit emirle (alışta bid, satışta ask) maker komisyonuyla, diğer ikisi taker olarak hesaplanır. Bu en iyimser senaryodur: emir hemen dolmayabilir ve o sırada diğer fiyatlar değişebilir.
- Tarayıcı her borsa için komisyonsuz farka göre en iyi 50 döngüyü ve borsanın komisyonuyla en iyi 50 döngüyü saklar. Sayfa sıralamayı seçtiğin komisyona göre yeniden yapar.

## Transfer durumu (yatırma / çekme)

Spatial tablosundaki **Transfer** sütunu, coinin alış borsasından çekilip satış borsasına yatırılıp yatırılamayacağını gösterir:

| Rozet | Anlamı |
|---|---|
| ✓ TRC20 | Alış borsasında çekme, satış borsasında yatırma bu ağda açık |
| ✗ closed | Taraflardan birinde kapalı. Bu çift en iyi fırsat olarak seçilmez |
| ? unknown | Borsa durumu API anahtarı olmadan paylaşmıyor ya da iki borsanın ağ isimleri eşleşmiyor |

- Durumu herkese açık veren borsalar: KuCoin, Gate, HTX, Bitget, Bitfinex, XT. Durum 5 dakikada bir yenilenir.
- Binance, OKX, Bybit, MEXC ve BingX bu bilgiyi sadece API anahtarıyla veriyor. Kraken, Crypto.com, Deepcoin ve BtcTurk için ccxt üzerinden durum gelmiyor. Bu borsalardan geçen rotalar "unknown" görünür.
- Ağ isimleri borsadan borsaya farklı yazılıyor (`ARBONE` / `ARBITRUM`, `AVAXC-CHAIN` / `AVAXC` gibi). Yaygın olanlar `arbitrage/transfers.py` içinde eşleştiriliyor. Eşleşmeyen bir ağ "kapalı" değil "unknown" sayılır.
- Sayfadaki filtre: **Any** her çifti gösterir. **Hide closed** varsayılandır ve kapalı rotaları atlar. **Open only** sadece transferi doğrulanmış rotaları gösterir.

## Yayına alma

`web/` klasörü tamamen statiktir: PHP, veritabanı veya derleme gerekmez. Tarayıcının `web/data/` içine yazdığı JSON dosyalarını okur.

- **Kendi sunucunda (VPS):** `web/` klasörünü nginx veya Apache ile yayınla. `python -m arbitrage run` komutunu systemd servisi olarak sürekli çalıştır.
- **Paylaşımlı hostingde:** Sürekli çalışan işlemlere izin verilmiyorsa cron ile her dakika `python -m arbitrage once --out /yol/web/data` çalıştır. `web/.htaccess` dosyası eski `.php` adreslerini yeni sayfalara yönlendirir.
- Binance ve Bybit ABD IP'lerinden gelen istekleri engeller. Sunucuyu ABD dışında seç.

## Proje yapısı

```
arbitrage/
  exchanges.py   ccxt ile borsalardan spot fiyatları ve yatırma/çekme durumunu okur
  spatial.py     borsalar arası en iyi alış/satış çifti
  transfers.py   yatırma/çekme durumunu ayrıştırır, iki borsa arasında açık ağı bulur
  triangular.py  borsa içi üçlü döngüler
  scanner.py     tüm borsaları paralel tarar, JSON yazar, döngüyü yönetir
  server.py      yerel web sunucusu + arka planda tarayıcı
  cli.py         komut satırı
web/
  index.html, spatial.html, triangular.html, info.html, about.html, donate.html
  assets/        CSS ve JavaScript (jQuery veya Bootstrap yok)
  data/          tarayıcının ürettiği JSON dosyaları (git'e girmez)
tests/           birim testleri (ağ bağlantısı gerektirmez)
```

## Testler

```bash
python -m unittest
```

## Neler değişti (v3)

- Eski koddaki 19 borsanın 13'ü kapanmış ya da API'si değişmişti (AAX, FTX, Liquid, Bittrex, Bithumb Global, Gokumarket ve diğerleri). Spatial sayfasının sütunları AAX verisinden üretildiği için tablo tamamen boş kalıyordu. Borsalar artık ccxt üzerinden okunuyor. Yeni bir borsa eklemek için `--exchanges` listesine adını yazmak yeterli.
- Eski tarayıcı `run()` fonksiyonunu kendi içinden çağırıyordu ve yaklaşık 2 saat sonra `RecursionError` ile çöküyordu. Yeni sürümde normal bir döngü var ve tek bir borsanın hatası taramayı durdurmuyor.
- Hesaplamalar alış/satış fiyatı ve komisyon dahil yapılıyor. Hacim filtresi ve yanlış token tespiti eklendi.
- Üçgen arbitraj artık sadece Binance'in BTC/ETH/BNB üçlüleriyle sınırlı değil: her borsadaki her döngü taranıyor.
- Site PHP, Bootstrap 4, iki ayrı jQuery sürümü ve lisans gerektiren Font Awesome Pro olmadan yeniden yazıldı. Coin arama, filtreler, borsa seçimi ve sıralama eklendi.
- Bozuk MetaMask bahşiş butonu kaldırıldı. Adres tırnaksız bir sayı olarak yazıldığı için hassasiyet kaybına uğruyordu.
