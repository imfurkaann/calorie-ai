# CaloriAI teknik inceleme ve geliştirme kararı

Tarih: 16 Temmuz 2026

## Sonuç

Eski sürüm, modelin yiyecek/porsiyon güven puanını doğrudan dar bir kalori hata payına çeviriyor, referans yokken sabit tabak/el ölçüleri kullanıyor, USDA aramasında ilk sonucu seçiyor ve ağırlık eksikse 100 gram varsayıyordu. Bu davranışlar gerçekte olduğundan daha kesin sonuç üretebilirdi.

Yeni sürüm maliyet için düşük fiyatlı ilk geçiş + koşullu güçlü model, doğruluk için katı şema + muhafazakâr USDA eşleştirmesi, dürüstlük için ayrı kimlik/porsiyon sinyalleri ve genişleyen kalori aralıkları kullanır. Ancak gerçek başarı oranı, etiketli veri seti çalıştırılmadan iddia edilemez.

## Araştırmadan çıkan temel gerçek

Tek RGB fotoğrafta gerçek ölçek ve derinlik tam olarak bilinmez; porsiyon kestirimi matematiksel olarak eksik bilgili bir problemdir. Bilinen ölçüde referans nesnesi veya ikinci açı sonucu iyileştirir. [Tek görüntü ve referans çalışması](https://pmc.ncbi.nlm.nih.gov/articles/PMC4152011/), [referans nesnesiyle porsiyon ölçümü](https://pmc.ncbi.nlm.nih.gov/articles/PMC5035274/).

Güncel çalışmalar da yiyecek tanımanın porsiyon ve enerji ölçümünden daha kolay olduğunu gösteriyor:

- 52 fotoğraflık 2025 çalışmasında en iyi enerji MAPE değeri yaklaşık %35,8; büyük porsiyonlarda sistematik eksik tahmin görüldü. [PubMed](https://pubmed.ncbi.nlm.nih.gov/41081011/)
- 114 öğünlük çalışmada tanıma %93 olsa da orta/büyük porsiyon ve besin anlaşması zayıftı. [PubMed](https://pubmed.ncbi.nlm.nih.gov/40004936/)
- 2026 karşılaştırması, mimari seçimin performans varyansının %99,6'sını açıkladığını; yüksek kaliteli telefon fotoğraflarının daha iyi olduğunu ve beslenme uzmanlarının hâlâ belirgin üstün olduğunu bildirdi. [Scientific Reports](https://www.nature.com/articles/s41598-026-58755-w)
- Otoriter besin verisiyle RAG kullanan DietAI24, yalnızca model tahminine göre MAE'yi %63 azalttı. Bu, veri tabanı katmanının önemini destekler. [Communications Medicine](https://www.nature.com/articles/s43856-025-01159-0)
- Sistematik derleme, görüntü tabanlı sistemlerin mutlak/bağıl hata ve güvenilir ground truth ile değerlendirilmesini önerir. [PubMed](https://pubmed.ncbi.nlm.nih.gov/38060823/)

Bu nedenle ürün dili “kesin kalori” değil, “kanıta dayalı tahmin ve aralık” olmalıdır. Klinik, sporcu tartımı veya insülin dozu gibi hassas kullanım hedeflenmemelidir.

## Eski sürümde bulunan önemli riskler

| Risk | Etki | Yapılan değişiklik |
|---|---|---|
| Her istekte GPT-4o | Gereksiz maliyet | Ekonomi modeliyle başla, belirsizde yükselt |
| Gemini 1.5 Pro yedeği | Model 29 Eylül 2025'te kapatıldı | Gemini 3.5 Flash |
| `json_object` | Alan/tür garantisi zayıf | Pydantic tabanlı strict `json_schema` |
| Sabit 26 cm tabak / 18 cm el | Sahte ölçek ve dar porsiyon | Sadece ölçüsü gerçekten bilinen referans |
| Tek “confidence” değeri | Tanıma ve porsiyon hatası karışıyor | İki ayrı sinyal |
| Güven puanından ±%10/20/35 | Kalibre edilmemiş kesinlik | Porsiyon/kaynak temelli, açıkça kalibre edilmemiş aralık |
| Eksik ağırlık = 100 g | Sessiz ve ciddi yanılma | Ağırlık yoksa yok; geniş belirsizlik |
| USDA ilk sonuç | Yanlış yiyecek/çiğ-pişmiş eşleşmesi | Token, hazırlama durumu ve kaynak skoru; zayıf eşleşmeyi reddet |
| USDA çağrıları sıralı | Yüksek gecikme | Sınırlı eşzamanlı sorgu |
| Ağırlık ölçeklerken metadata da çarpılıyordu | FDC kimliği/skoru bozulabiliyordu | Yalnız besin alanlarını ölçekle |
| EXIF yönünü silmeden önce düzeltmeme | Yan dönmüş telefon görseli | Önce yön düzeltme, sonra temizleme |
| HEIC iddiası ama decoder yok | Üretimde dosya açılmaz | `pillow-heif` |
| Sınırsız piksel/bütün dosyayı okuma | Bellek ve DoS riski | Piksel sınırı ve limit+1 byte okuma |
| Kök URL'nin dosyaya göre HTML/JSON olması | Kararsız API | `/` JSON, `/demo` ayrı |
| Sabit 33 kcal/kg günlük ihtiyaç | Sağlık açısından eksik | Yalnız açık günlük hedef varsa yüzde |
| Sentetik şekillerle “vision testi” | Gerçek başarıyı ölçmez | JSONL etiketli değerlendirme aracı |

## Model ve maliyet kararı

OpenAI görüntü girişinde `detail` seviyesinin token/maliyet etkisini ve sayımın yaklaşık olabileceğini açıkça belirtiyor. [Vision rehberi](https://developers.openai.com/api/docs/guides/images-vision/).

Seçilen varsayılanlar:

- İlk geçiş: `gpt-5.4-mini`. Görüntü girişi ve structured output destekler; güncel liste fiyatı giriş $0,75/M, çıkış $4,50/M token. [Model sayfası](https://developers.openai.com/api/docs/models/gpt-5.4-mini)
- Yükseltme: `gpt-5.6-terra`. Daha güçlü ve pahalı denge modeli; giriş $2,50/M, çıkış $15/M token. [Model sayfası](https://developers.openai.com/api/docs/models/gpt-5.6-terra)
- Sağlayıcı arızası yedeği: `gemini-3.5-flash`. Güncel model ve fiyat bilgisi Google belgelerindedir. [Model](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash), [fiyat](https://ai.google.dev/gemini-api/docs/pricing)

Sabit “istek başı maliyet” vermek doğru değildir; görüntü boyutu, detail seviyesi ve çıktı tokenı değişir. API bu yüzden gerçek token kullanımından tahmini maliyet üretir. Fiyat alanları ayarlanabilir. OpenAI de maliyeti düşürmek için istek/token azaltma ve uygun küçük model seçimini önerir. [Maliyet optimizasyonu](https://developers.openai.com/api/docs/guides/cost-optimization).

## Besin verisi kararı

USDA FoodData Central arama ve detay uç noktaları kullanılmaya devam eder. `DEMO_KEY` yalnızca 30 istek/saat ve 50 istek/gün içindir; üretimde kişisel ücretsiz anahtar gereklidir. [USDA API rehberi](https://fdc.nal.usda.gov/api-guide/).

TürKomp, Türk yemekleri için değerlidir; 645 gıda içerir fakat ticari kullanım/kopyalama koşulları izin veya ücret gerektirir. Lisans alınmadan otomatik kopyalama yapılmamalıdır. [TürKomp](https://turkomp.tarimorman.gov.tr/main).

Sonraki doğruluk artışı için lisanslı Türk tarif/besin verisi eklenmeli; karışık yemeklerde tarif bileşenleri ve yağ miktarı kullanıcıdan alınmalıdır.

## Yeni karar akışı

1. Girdi gerçek dosya imzası, boyut ve piksel sınırıyla doğrulanır.
2. EXIF yönü uygulanır, metadata temizlenir, görüntü en çok 1536 px'e indirilir.
3. Model giriş türünü sınıflandırır ve sadece görünen kanıtı raporlar.
4. Ekonomi modeli yeterliyse sonuç kullanılır; belirlenmiş kalite sinyalleri başarısızsa güçlü modele yükseltilir.
5. Her öğe için özel İngilizce, pişmiş/çiğ durumu içeren USDA sorgusu yapılır.
6. Güçlü eşleşme varsa veri tabanı; yoksa açık etiketli geniş aralıklı AI tahmini kullanılır.
7. Porsiyon ve kaynak belirsizliği kalori alt/üst sınırlarına yayılır.
8. Paket/etiket/menüde tüketilen miktar bilinmiyorsa sistem kesin tüketim varsaymaz, soru sorar.
9. Yanıt model, yükseltme, token, gecikme ve tahmini maliyeti bildirir.

## Doğruluğu artırmak için ürün tasarımı

En büyük kazanım yalnız model değiştirmekten gelmez. Kullanıcı akışı şu bilgileri isteğe bağlı ama kolay biçimde toplamalıdır:

- ikinci açı veya kısa video
- bilinen hacimli tabak/kase ya da standart kart
- paketin gramı ve tüketilen oran
- tarif/marka, yağ ve sos bilgisi
- “tamamını yedim / şu kadar kaldı” bilgisi
- besin etiketinin yakın fotoğrafı

Yapılandırılmış metin açıklamalarının performansı artırabildiği güncel çalışma tarafından da destekleniyor. [PubMed](https://pubmed.ncbi.nlm.nih.gov/41305663/).

## Değerlendirme ve yayın kapısı

OpenAI, ileri optimizasyondan önce en az 20 ground-truth değerlendirme sorusuyla başlanmasını öneriyor; bu proje için 100–300 çeşitli gerçek fotoğraf daha sağlıklı bir başlangıçtır. [Accuracy optimization](https://developers.openai.com/api/docs/guides/optimizing-llm-accuracy).

`scripts/evaluate.py` şu metrikleri üretir:

- kalori MAE ve MAPE
- ağırlık MAE ve MAPE
- yiyecek recall
- gerçek değerin döndürülen aralıkta kalma oranı
- p50/p95 gecikme
- güçlü modele yükseltme oranı
- ortalama ve toplam tahmini AI maliyeti

A/B kararları aynı kilitli veri setinde yapılmalıdır. Ortalama tek başına yeterli değildir; porsiyon büyüklüğü, yemek türü, fotoğraf kalitesi ve giriş türüne göre hata dilimleri ayrıca incelenmelidir.

## Henüz tamamlanmamış üretim işleri

Bunlar doğruluk çekirdeğinden ayrıdır fakat genel internete açmadan gereklidir:

- kullanıcı/API anahtarı kimlik doğrulaması
- gerçek rate limiting ve kullanıcı bütçesi
- aynı görsel için içerik hash önbelleği
- kalıcı metrik/izleme ve hata örneği inceleme
- veri saklama/onay politikası
- lisanslı Türk yemek veri katmanı
- gerçek etiketli veri seti ve düzenli regresyon kapısı
- yüksek riskli sağlık kullanımına karşı ürün uyarıları

Önce gerçek veri seti ölçülmeli; ardından yükseltme eşikleri, model çifti, görsel detail seviyesi ve prompt birlikte optimize edilmelidir.
