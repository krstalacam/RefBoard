# RefBoard

**PureRef + Figma** tarzı yerel referans panosu: görselleri sürükle-bırak ya da Pinterest'ten içe aktar,
çerçeveler, notlar ve oklarla düzenle. Claude Code, Gemini gibi yapay zekâ ajanları da panoyu
`refboard_cli.py` üzerinden düzenleyebilir.

👉 **[Web sitesi](https://krstalacam.github.io/RefBoard/)**

## Kurulum (Windows)
**cmd** ya da **PowerShell** aç, şu satırı yapıştır (ikisinde de aynı):
```powershell
powershell -c "irm raw.github.com/krstalacam/RefBoard/main/get-refboard.ps1 | iex"
```
Kurulum penceresi açılır (konsolu kapatabilirsin): klasörü seç (ör. `D:\RefBoard`), **Kur**'a bas. Bitince RefBoard
kendiliğinden açılır. Yönetici izni de Python da gerekmez (kurulumla gelir); tarayıcıdan exe indirilmediği için
SmartScreen uyarısı çıkmaz. Aynı komutu tekrar çalıştırmak onarım / yeniden kurulum yapar; panoların ve görsellerin kalır.

Kurduktan sonra yerini değiştirmek için: **Menü → Hakkında → Konum → Taşı…** RefBoard kapanır, panoları ve
görselleriyle birlikte yeni klasöre taşınır, kısayollar güncellenir ve yeniden açılır. Ajanların skill'leri yeni yolu
RefBoard'un ilk açılışında kendiliğinden alır.

RefBoard kendini otomatik günceller: yeni sürüm arka planda iner, altta **"Güncelleme hazır · Yeniden başlat"** çıkar.
Basınca (ya da uygulamayı bir sonraki açışta) "RefBoard güncelleniyor" ekranı açılır; yeni sürüm açılmazsa önceki sürüme dönülür.
Panoların ve görsellerin kurulum klasöründeki `data\` içinde durur, güncellemeler onlara dokunmaz.

Kaldırmak için: **Ayarlar → Uygulamalar → RefBoard → Kaldır** (verilerini saklamayı seçebilirsin).

## Özellikler
- **İçe aktarma:** Pinterest pano/pin linki, görsel URL'si, sürükle-bırak veya `Ctrl+V`. Görseller yerel kütüphanede saklanır, projeler arasında tekrar kullanılır.
- **Pano:** çerçeveler, notlar, oklar; orta tuş / `Space` + sürükle ile kaydır, tekerlekle yakınlaş (%7–800).
  `G` gri ton, `F` sığdır, `P` ızgara diz, `Tab` panelleri gizle.
- **Beğen / Beğenme:** görsele sağ tık → üstte iki başparmak düğmesi (ya da `J` beğen / `K` beğenme; aynı işarete tekrar basınca kalkar; çoklu seçimde hepsine). Kartta yeşil / kırmızı çerçeve. Ajanlar `likes` komutuyla beğenilenleri sayfa sayfa kontak PNG olarak görür, süzgeç ve sıfırlama (`feedback-reset`) ajanın işidir; ekran görüntüsü göndermek gerekmez.
- **Hareketli görseller:** GIF, animasyonlu WebP ve kısa videolar (`.mp4`, `.webm`) panoda ve ön izlemede oynar (yalnız ekranda görünenler). Kütüphane 100.000 görsele kadar sayfa sayfa (200'er) yüklenir.
- **Geçmiş:** her değişiklik geri alınabilir; yedekler; ajanların yaptığı işler adlarıyla görünür.
- **Dışa aktarma:** tam pano veya tek çerçeve için yüksek çözünürlüklü PNG; Blender/Unity için klasörlere dışa aktarma.
- **Ajanlar:** RefBoard, Claude Code ve Gemini için skill'ini kendisi kurar ve günceller; diğer ajanlar
  `refboard_cli.py register` ile kendini tanıtır. Ayrıntılar: [AGENT_GUIDE.md](AGENT_GUIDE.md).

## Geliştirme
```powershell
pip install -r release\requirements.txt
python server.py            # http://127.0.0.1:8765
```
Masaüstü penceresiyle denemek için `start.bat`: kaynak klasördeki kodla açar. Python / JS / CSS değişikliklerinde
derleme gerekmez (pencereyi kapatıp aç ya da `Ctrl+R`); `RefBoard.exe` yalnızca `launcher_*.cs` değişince kendiliğinden
yeniden derlenir. Geliştirme kopyası kurulu RefBoard'un yanında aynı anda açılabilir, verileri ayrıdır.

**Yeni sürüm yayınlamak:** `release.cmd --notes "Ne değişti"`. Sürümü artırır, gömülü Python + paketleri ve uygulama
zip'ini derler, GitHub'daki `feed` sürümüne yükler ve commit + push yapar. İlk kurulum `get-refboard.ps1` ile olur
(derlenecek bir kurulum exe'si yok).
Kurulu RefBoard'lar 6 saatte bir (ve her açılışta) `latest.json`'a bakar.
