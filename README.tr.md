# Stok ve Sipariş Planlayıcı (Inventory Reorder Planner)

[English](README.md) · **Türkçe**

**Bu hafta neyi, ne kadar ve kimden sipariş etmeli?** Satış geçmişinizi ve stok durumunuzu yükleyin;
araç her ürün için tahmin, ürün sınıfına göre emniyet stoğu, koli ve minimum sipariş miktarına (MOQ)
yuvarlanmış sipariş adetleri ve tedarikçi başına hazır bir satınalma siparişi verir. Ayrıca tükenmek
üzere olan ürünleri, paranın bağlandığı stoğu ve sipariş vermek yerine yapılabilecek depolar arası
transferleri gösterir.

**[Canlı uygulamayı deneyin →](https://inventory-reorder-planner-cyqlkvlf4ef3arxxqouqqy.streamlit.app/)** (demo mağaza hazır yüklü, isterseniz kendi dosyalarınızı yükleyin)

> Uygulama, Excel çıktısı ve kod İngilizcedir; bu sayfa İngilizce README'nin Türkçe karşılığıdır.

![Demo](docs/screenshots/demo.gif)

En çok satan ürününüz tükenmek üzereyken depoda aylarca yetecek yavaş stok bekliyor olabilir. Ezberden ya
da "geçen ay ne sattıysak o kadar" mantığıyla verilen haftalık sipariş ikisini de kaçırır; en çok da
sezonda, yani en önemli olduğu dönemde. Bu araç haftalık siparişi kontrol edilebilir bir hesaba çevirir.

## Ne veriyor?

| | |
|---|---|
| **Bu haftanın satınalma siparişleri** | tedarikçi başına; adet, koli, MOQ, maliyet ve varış tarihiyle; her tedarikçi için ayrı Excel sayfası |
| **Tükenme riski** | stoğu bir teslimat gelene kadar yetmeyecek ürünler ve şimdi verilmesi gereken sipariş |
| **Bağlı sermaye** | tahmini talebin 26 haftasından fazla stok ve 12+ haftadır satmayan ürünler |
| **Transferler** | 8+ haftalık stoğu olan bir lokasyonun yanında 2 haftanın altında kalan bir lokasyon: yeniden almak yerine taşıyın |
| **Sezon uyarıları** | talebi artmak ya da düşmek üzere olan ürünler; sipariş geçen ayı değil sezonu izler |
| **MOQ uyarıları** | minimum siparişi ürünün ihtiyacından çok daha fazlasını aldıran tedarikçiler |
| **Politika testi** | son 26 hafta sizin talebinizle yeniden oynatılır: bu politika, basit kurallara karşı |

Demo mağazada (200 ürün, 6 tedarikçi, 3 depo, 5 Aralık 2011 haftası için plan):

| Bu hafta sipariş | Tükenme riski | Stok değeri | Bağlı sermaye | Tahmin hatası |
|---|---|---|---|---|
| **£110,978**, 81 satır, 6 tedarikçi | **12 ürün**, 4'ü A sınıfı | £230,826, 11 haftalık stok | **£21,644** | %28 WAPE |

![Genel görünüm](docs/screenshots/overview.png)

## İşe yarıyor mu? Gerçek talep üzerinde politika testi

Son 26 hafta (6 Haziran – 28 Kasım 2011, sonbahar zirvesi dahil) gerçek talep üzerinde hafta hafta yeniden
oynatılır. Her hafta her politika yalnızca geçmişi görür, sipariş verir ve siparişi ürünün tedarik süresi
sonunda teslim alır; stok bulamayan talep kaybolur.

| Politika | Karşılanan talep | Eyl–Kas karşılanan | Kayıp satış | Eyl–Kas kayıp satış | Ortalama stok |
|---|---|---|---|---|---|
| Pratik kural: 4 haftada bir, son 4 haftanın satışı kadar sipariş | %71,9 | %63,5 | £466,698 | £362,329 | £108,615 |
| Aynı stok, düz 4 haftalık ortalama | %91,3 | %89,2 | £149,398 | £106,489 | £224,453 |
| **Bu araç** | **%93,6** | **%93,6** | **£115,924** | **£69,629** | £224,454 |

Ortadaki politika, 26 hafta boyunca araçla **aynı ortalama stok değerini** tutacak şekilde kuruldu; yani
aradaki fark daha fazla paranın stokta durmasından değil, tahminden ve sınıfa göre emniyet stoğundan
geliyor. **Zirvede %35 daha az satış kaybediyor** (£69,629'a karşı £106,489). Araç dönem boyunca daha fazla
stok tutmuyor; stoğu farklı bir zamanda tutuyor, zirveden önce biriktiriyor (Eyl–Kas'ta ortalama stoğu
£259,870'e karşı £276,507, öncesinde daha düşük). Pratik kural stoğun yarısını tutar ve zirve talebinin
%63,5'ini karşılar; pek çok dükkânın gerçekte yaptığı bu olduğu için gösterildi. Yoğun aylar bir ayardır
(bu hediyelik toptancı için Eyl–Kas); aynı test sizin yoğun sezonunuzu da okur.

![Politika testi](docs/screenshots/policy_test.png)

## Plan nasıl hesaplanıyor?

1. **Talebi temizleme.** Ürün ve lokasyon başına haftalık satılan adet (haftalar pazartesi başlar). Ürünün
   olağan satış satırının 10 katından büyük ve 99. yüzdeliğinin üstündeki tek seferlik toptan satırlar o
   yüzdelik değerle sayılır; veri kontrolü bunu raporlar (demo: 1.350 satır, 313.485 adet, adetlerin
   %14'ü). İadeler ayrı tutulur. Eksik son hafta dışarıda bırakılır; plan son tam haftadan sonraki
   pazartesi içindir.
2. **Sınıflandırma.** ABC son 52 haftanın cirosuna göre (%80 / %15 / %5); XYZ, sezon etkisi çıkarıldıktan
   sonra haftalık talebin ne kadar dalgalandığına göre (X < 0,5, Y < 1,0, Z üstü). Sınıfa göre hizmet
   seviyesi: A %98, B %95, C %90 (değiştirilebilir).
3. **Tahmin.** İki yıllık haftalık veri, haftalık Holt-Winters modeli için kısa kalır; bu yüzden sezon,
   ürünün kategorisinin (ya da tüm mağazanın) toplam talebinden ölçülür ve 60+ haftalık geçmişi olan
   üründe ürünün kendi deseniyle harmanlanır. Altı basit yöntem (sezondan arındırılmış talep üzerinde 4 ve
   8 haftalık ortalama ve iki üstel düzeltme, düz 8 haftalık ortalama ve "geçen yılın aynı haftaları ×
   büyüme") son 12 haftada, 4 hafta ileriye geriye dönük test edilir; her ürün için en düşük WAPE kazanır.
4. **Politika** (periyodik gözden geçirme, her hafta):
   - emniyet stoğu = z × √((L+R)·σ² + d²·σL²); σ geriye dönük test hatasının talebe oranıdır, bu yüzden
     sezonda büyür
   - yeniden sipariş noktası = tedarik süresi + gözden geçirme haftası boyunca tahmini talep + emniyet stoğu
   - sipariş üst seviyesi = yeniden sipariş noktası + sipariş döngüsü (4 hafta) boyunca tahmini talep
   - yeniden sipariş noktasının altında: hedefe kadar sipariş, koli ve MOQ'ya yukarı yuvarlanır; teslimat
     gelmeden sezon bitiyorsa sipariş yok (Aralık'taki bir Noel ürünü gelecek yılı bekler)
5. **Lokasyonlar.** Siparişler tüm ağ için planlanır; her lokasyonun talep payı son 26 haftasından gelir ve
   bir lokasyonda 8+ hafta, diğerinde 2 haftadan az stok varsa stok taşınır.
6. **Kontroller.** Lokasyon stokları ağ toplamına, haftalık talep temizlenmiş satış satırlarına eşit olur;
   her ürünün tahmini vardır; satınalma sipariş satırları tedarikçi toplamlarına eşit olur. Uygulama
   bunları gösterir.

Eyl–Kas 2011 zirvesinde geriye dönük test (4 hafta ileri, 200 ürün, ayrıntı notebook'ta):

| | WAPE | Sapma (bias) |
|---|---|---|
| Bu araç (ürün başına en iyi yöntem, sezonu dikkate alır) | **%36,7** | **−%9,4** |
| Düz 8 haftalık ortalama | %39,3 | −%20,6 |
| Son 4 haftanın satışı | %39,4 | −%17,0 |

Düz ortalamalar yükselen sezonun gerisinde kalır: hafta hafta düşük tahmin eder ve raflar tam o zaman boşalır.

| Ürün planı | Stok sağlığı |
|---|---|
| ![Ürün planı](docs/screenshots/product_plan.png) | ![Stok sağlığı](docs/screenshots/stock_health.png) |

| Satınalma siparişleri | Lokasyonlar |
|---|---|
| ![Satınalma siparişleri](docs/screenshots/purchase_orders.png) | ![Lokasyonlar](docs/screenshots/locations.png) |

## Kendi dosyalarınızla kullanım

**Upload my own files** seçeneğini seçin ve tüm dosyaları birlikte bırakın. Her dosya kolonlarından
tanınır; yanlış tahmin ederse türünü değiştirebilirsiniz.

| Dosya | Gerekli mi | Kolonlar |
|---|---|---|
| Satış geçmişi | evet | `date`, `sku`, `quantity`; isteğe bağlı `location`, `unit_price`, `order_id`. Shopify *Orders* dışa aktarımı olduğu gibi çalışır. En az 6 ay; 60+ hafta sezonu ölçmeye, 38+ hafta politika testine yeter. |
| Stok durumu | sipariş adetleri için | `sku`, `on_hand`; isteğe bağlı `location`, `on_order`, `committed`. Shopify *Inventory* dışa aktarımı (On hand, Incoming, Committed) olduğu gibi çalışır. |
| Ürün kartı | isteğe bağlı | `sku`, `supplier`, `lead_time_weeks` ya da `lead_time_days`, `unit_cost`, `case_pack`, `moq`, `category` |

Eksik değerler varsayılanla doldurulur (tedarik süresi 4 hafta, koli 1, MOQ yok, maliyet fiyatın %50'si)
ve veri kontrolü hangilerinin doldurulduğunu yazar. Yalnızca satış dosyasıyla da tahmin, emniyet stoğu ve
yeniden sipariş noktalarını gösterir. Dosyalar saklanmaz. CSV, TSV, Excel ve `.gz` kabul edilir; ABD ve
Avrupa sayı biçimleri, gün/ay ve ay/gün tarihleri okunur.

![Yükleme](docs/screenshots/upload.png)

## Demo verisi: ne gerçek, ne değil

- **Gerçek:** UCI [Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii) veri
  setinden 200 ürünün haftalık talebi (D. Chen, CC BY 4.0, [doi:10.24432/C5CG6D](https://doi.org/10.24432/C5CG6D));
  İngiltere'de çevrimiçi satış yapan bir hediyelik eşya toptancısı, Aralık 2009 – Aralık 2011. Ürünler
  ciroya göre ilk 80 ve kataloğun geri kalanına yayılmış 120 üründen oluşur; yavaş ve düzensiz satan ürünler
  de içindedir. Sezon, geriye dönük test ve politika testi bu gerçek talepten gelir.
- **Sentetik** (`scripts/prepare_demo.py`, sabit seed): tedarikçiler, tedarik süreleri, maliyetler, koli
  adetleri, MOQ'lar, müşterilerin üç depoya dağılımı ve bugünkü stok. Beş durum bilerek yerleştirildi ve
  `sample_data/answer_key/stories.json` dosyasına yazıldı: tükenmek üzere 2 A ürünü, 35–60 haftalık stoğu
  olan 6 C ürünü, yanlış depoda kalmış 2 ürün, MOQ'su 20 haftalık talebe denk 2 ürün ve stok verilmiş ama
  satışı durmuş 6 gerçek ürün. Araç 18'ini de buluyor (test ediliyor). Sayılar gerçek bir depoyu değil,
  üreticiyi yansıtır.
- **Sınırlar.** Kayıp satış kayıtlı talebe göre sayılır; gerçekte bazı müşteriler beklerdi. Tahmin 4
  haftalık satışta hâlâ %28 hata yapıyor (WAPE); emniyet stoğu buna göre boyutlanır. Çok sayıda sıfır
  haftası olan yavaş ürünlere Croston tipi yöntemler uyardı; burada kurulmadı.

## Çalıştırma

```bash
python -m venv .venv
.venv/Scripts/activate            # Windows; diğerlerinde source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Komut satırı, Excel dosyasını yazar:

```bash
python -m stock_kit run                    # demo mağaza
python -m stock_kit run path/to/folder     # kendi satış, stok ve ürün kartı dosyalarınız
```

Demo verisini kaynaktan yeniden üretme (yaklaşık 45 MB indirir):

```bash
python scripts/download_data.py
python scripts/prepare_demo.py
```

Testler (`pip install -r requirements-dev.txt`): `pytest` 37 test çalıştırır: dosya okuma ve tanıma (gün/ay
tarihler dahil), talep temizliği, elle hesaplanmış tablolarla politika matematiği, koli ve MOQ yuvarlama,
transferler, tahminler, yerleştirilen hikâyeler, kısa geçmişler, Excel dosyası ve uygulama.

## Proje yapısı

```
app.py                  Streamlit uygulaması
stock_kit/              motor (içinde Streamlit yok)
  readers, schema, detect, loaders   dosya okuma, kolon tanıma, varsayılanlar
  demand.py + sql/      DuckDB ile haftalık talep ve ABC sıralaması
  classify, forecast, policy, allocate, simulate, insights, engine
  charts.py, report.py  Plotly grafikleri, Excel dosyası
  __main__.py           komut satırı
configs/default_settings.yaml   hizmet seviyeleri, sipariş döngüsü, eşikler
scripts/                indirme ve demo üreticisi
sample_data/            demo mağaza ve doğru cevap dosyası
notebooks/case_study.ipynb      yukarıdaki rakamların arkasındaki analiz
tests/
```

Python 3.11 · pandas · NumPy · DuckDB · Streamlit · Plotly · openpyxl. MIT lisansı.
