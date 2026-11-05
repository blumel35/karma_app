"""
core/pano_export.py

Talep/Portföy kayıtlarını tek dosyalık, bağımsız (offline açılabilen) bir
HTML "ilan panosu"na dönüştürür:

- Üstte sabit (sticky) A-Z ilçe indeksi — sadece o an listede karşılığı
  olan harfler tıklanabilir, diğerleri soluk/pasif görünür.
- Bir harfe tıklayınca sayfa o ilçe grubuna kayar (native #anchor, JS yok).
- Her ilan bir kart: İşlem Tipi rozeti (Satılık/Kiralık renk kodlu),
  özet, bütçe/fiyat, danışman, tarih.
- Karta tıklayınca (<details>/<summary>, JS gerektirmez) mail konusu ve
  temizlenmiş mail içeriği açılır.
- Tek HTML dosyası — CSS gömülü, dış bağımlılık yok, mail eki olarak da
  gönderilebilir, WhatsApp/Drive ile paylaşılabilir, tarayıcıda açılır.

rapor_export.py ile aynı yardımcı fonksiyonları (HTML temizleme, işlem
tipi normalize etme, isim/tarih kısaltma) paylaşır — mantık tekrarını
önlemek için oradan import edilir.
"""

from io import BytesIO
from datetime import datetime
from email.utils import parsedate_to_datetime
from html import escape as _esc
import uuid
import json

import streamlit as st

from core.rapor_export import (
    _islem_tipi_norm,
    _isim_ayikla,
    _tarih_kisalt,
    _html_temizle,
)

TURK_ALFABE = list("ABCÇDEFGĞHIİJKLMNOÖPRSŞTUÜVYZ")

# İlan Vitrini uygulamasının paletinden ilham alındı (navy/gold/sage
# vurgular, Montserrat+Inter yazı ikilisi) — Karma App'in Excel
# çıktısındaki navy/gold kimliğiyle de uyumlu.
# GÜNCELLEME (18.09.2026, Meltem: "arka fon ... gri tonlarda olsun" +
# "iç kısımlar krem sarı kalmış"): bu dosya, Danışman Panosu'nun
# components.html ile GÖMÜLÜ AYRI bir HTML belgesi ürettiği için
# core/danisman_ortak.py'deki zemin değişikliği buraya hiç yansımıyordu
# — CREAM/CREAM_2/BORDER/BORDER_STRONG eskiden sıcak krem-tonlarıydı,
# artık o değişiklikle aynı nötr gri aileye çekildi. NAVY/GOLD/SAGE/RED
# (rozetler, başlıklar, vurgular — asıl "sıcaklık") BİLİNÇLİ OLARAK
# değişmedi.
CREAM = "#F3F4F6"
CREAM_2 = "#EAEDF1"
CARD_BG = "#FFFFFF"
INK = "#2B271F"
MUTED = "#8A8271"
NAVY = "#1C2B47"
NAVY_SOFT = "#4B5A76"
RED = "#C23B32"
GOLD = "#B98A2C"
SAGE = "#5F8266"
BORDER = "#E1E4E9"
BORDER_STRONG = "#C9CED6"

SATILIK_BG = "#EFE6DA"
SATILIK_FG = GOLD
KIRALIK_BG = "#E4EEE6"
KIRALIK_FG = SAGE
BELIRSIZ_BG = "#EEE9E1"
BELIRSIZ_FG = MUTED

# İlçe kartlarının sol renk şeridi için — İlan Vitrini'ndeki districtColor
# hash mantığının Python karşılığı.
ILCE_PALET = ["#C23B32", "#1C2B47", "#B98A2C", "#5F8266", "#7A5C8E", "#3E7C8A", "#A4522E", "#5A6B4E", "#8A4A66"]


def _ilce_renk(ilce_adi):
    metin = str(ilce_adi or "")
    h = 0
    for ch in metin:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return ILCE_PALET[h % len(ILCE_PALET)]


_TR_BUYUK_HARF = {"i": "İ", "ı": "I", "ç": "Ç", "ş": "Ş", "ö": "Ö", "ü": "Ü", "ğ": "Ğ"}


def _ilce_normalize(isim):
    """
    'urla' ve 'Urla' gibi büyük/küçük harf farklılıklarının panoda AYRI
    ilçe grupları olarak görünmesini engeller — ilk harfi Türkçe'ye
    uygun büyütüp gerisini küçültür (Python'un varsayılan .capitalize()
    metodu Türkçe İ/I ayrımını doğru yapmadığı için elle yapılıyor).
    """
    isim = (isim or "").strip()
    if not isim:
        return isim
    ilk = isim[0]
    ilk_buyuk = _TR_BUYUK_HARF.get(ilk, ilk.upper())
    geri_kalan = isim[1:].lower().replace("i̇", "i")
    return ilk_buyuk + geri_kalan


def _ilce_al(v):
    ilceler = v.get("ilceler") or []
    if ilceler and ilceler[0]:
        ilce = ilceler[0]
    else:
        ilce = (v.get("ilce") or "").strip()
    if not ilce or ilce == "Diğer Bölge":
        return "Diğer"
    return _ilce_normalize(ilce)


def _harf_al(ilce_adi):
    if not ilce_adi:
        return "#"
    ilk = ilce_adi.strip()[0].upper()
    return ilk if ilk in TURK_ALFABE else "#"


def _rozet_renk(islem_tipi):
    if islem_tipi == "Satılık":
        return SATILIK_BG, SATILIK_FG
    if islem_tipi == "Kiralık":
        return KIRALIK_BG, KIRALIK_FG
    return BELIRSIZ_BG, BELIRSIZ_FG


def _kaynak_etiket(v):
    """
    İlanın nereden geldiğini gösterir — Karma App'in kendi
    2_Talep_Tablosu.py / 3_Portfoy_Tablosu.py sayfalarındaki AYNI
    "zeta/zeta1/zeta2/ofis" tanıma mantığıyla birebir uyumlu tutuluyor,
    böylece bir kaydın etiketi her iki ekranda da tutarlı görünür:
    - 'zeta', 'zeta1', 'zeta2', 'ofis' → Danışman Panosu'ndan elle
      girilmiş → "Zeta"
    - diğer her şey (startkey_mail, boş, vb.) → mail sisteminden gelen
      gerçek Startkey trafiği → "Startkey"
    """
    ZETA_DEGERLERI = {"zeta", "zeta1", "zeta2", "ofis"}
    kaynak = str(v.get("kaynak") or "").strip().lower()
    if kaynak in ZETA_DEGERLERI:
        return "Zeta"
    return "Startkey"


# core/danisman_ortak.py'deki AYNI sabit — döngüsel import olmasın diye
# (danisman_ortak.py zaten bu modülü import ediyor) burada TEKRAR
# tanımlanıyor, _kaynak_etiket()'teki ZETA_DEGERLERI ile aynı desen.
ILAN_PORTAL_DEGERLERI = {"zeta1", "zeta2"}


def _portal_ilani_mi(v):
    return str(v.get("kaynak") or "").strip().lower() in ILAN_PORTAL_DEGERLERI


def _sayi_ayikla(deger):
    """Fiyat/ilk_fiyat gibi alanları güvenle sayıya çevirir — Supabase'den
    hem sayı hem metin ('7200000', '7200000.0') gelebiliyor. Ayrıştırılamazsa
    None döner (çağıran taraf bu durumda satırı sessizce atlıyor)."""
    if deger in (None, "", "None"):
        return None
    try:
        return float(deger)
    except (TypeError, ValueError):
        return None


def _sayi_formatla(sayi):
    """1234567 -> '1.234.567' (Türkçe binlik ayraç, TL eki YOK — çağıran
    taraf ekliyor, birim burada sabitlenmesin diye)."""
    try:
        return f"{int(round(sayi)):,}".replace(",", ".")
    except (TypeError, ValueError):
        return str(sayi)


def _tarih_saat_kisalt(tarih_str):
    """_tarih_kisalt (core/rapor_export.py) ile AYNI görevi yapar ama
    SAAT bilgisini de korur (13.08.2026 — 'mail zamanı da görünsün'
    isteği üzerine). rapor_export.py'ye BİLEREK DOKUNULMADI — orası
    başka ekranlarda (muhtemelen Pazar Raporu vb.) da kullanılıyor,
    davranışını değiştirmek riskli olurdu. Bu, sadece kart görünümüne
    özel, tamamen ayrı ve yeni bir yardımcı. kayit_tarihi RFC822
    formatında (mail Date header'ı, danisman_ortak.py'nin _yeni_talep_
    ekle/_yeni_portfoy_ekle'sinin ve revy_sync.py'nin ürettiği format)
    — parsedate_to_datetime ile ayrıştırılıyor, ayrıştırılamazsa boş
    string dönüyor (kart o zaman hiç tarih göstermez, hatalı bir tarih
    göstermez)."""
    if not tarih_str:
        return ""
    try:
        d = parsedate_to_datetime(tarih_str)
        return d.strftime("%d.%m.%Y %H:%M")
    except (TypeError, ValueError, OverflowError):
        return ""


def _guncelleme_saat_kisalt(iso_str):
    """guncelleme_tarihi (ISO formatında — revy_sync.py'nin her senkron
    çalıştığında yazdığı alan) için tarih+saat kısaltması. Şu an
    ÇOĞUNLUKLA sadece Zeta Portföyleri kayıtlarında dolu — mail/manuel
    Talep-Portföy kayıtlarında bu alan genelde hiç yazılmıyor (o akış
    bu alanı hiç set etmiyor), bu durumda fonksiyon boş string döner ve
    kart o satırı hiç göstermez (uydurma bir 'son güncelleme' bilgisi
    göstermek yerine sessizce atlanır)."""
    if not iso_str:
        return ""
    try:
        temiz = iso_str.replace("Z", "+00:00")
        d = datetime.fromisoformat(temiz)
        return d.strftime("%d.%m.%Y %H:%M")
    except (TypeError, ValueError):
        return ""


def _kart_html(v, kayit_tipi, favori_destekli=False, favorili_mi=False):
    islem = _islem_tipi_norm(v)
    bg, fg = _rozet_renk(islem)
    danisman = _esc(_isim_ayikla(v.get("talep_eden_danisan", "")) or "-")
    # YENİ (13.08.2026): "Köprü" notu — bu kaydı giren danışmanın kendi
    # müşterisi değil, başka bir kaynaktan gelip havuza AKTARILDIĞI
    # bilgisi. Kişisel bilgi (müşteri adı/telefonu) ASLA burada değil —
    # sadece Kendi Kayıtlarım'da, kaydı girenin kendisine görünür.
    kopru_notu = (
        ' <span class="kart-kopru-notu">(Köprü)</span>'
        if str(v.get("iliski_tipi") or "").strip().lower() == "kopru" else ""
    )
    # DÜZELTME (13.08.2026): Sadece tarih değil, saat de gösteriliyor —
    # mail kaynaklı kayıtlarda mailin gerçek gelme saati, Zeta
    # Portföyleri'nde ilk senkron anı. _tarih_kisalt (rapor_export.py)
    # yerine yeni, ayrı _tarih_saat_kisalt kullanılıyor (yukarıdaki
    # fonksiyon tanımına bakınız — paylaşılan rapor kodu değiştirilmedi).
    tarih = _esc(_tarih_saat_kisalt(v.get("kayit_tarihi", "")))
    # 04.11.2026: aynı talep art arda gönderilmişse (core/mukerrer.py) tek kartta, '×N' rozetiyle.
    try:
        _adet = int(v.get("mukerrer_adet") or 1)
    except (TypeError, ValueError):
        _adet = 1
    if _adet > 1:
        tarih += f' · <b title="Aynı talep {_adet} kez gönderildi">×{_adet} gönderim</b>'
    mulk = _esc(v.get("mulk_tipi") or "Belirsiz")
    oda = _esc(v.get("oda_sayisi_m2") or "-")
    ozet = _esc(v.get("ozet") or v.get("ozel_kriterler") or v.get("ozellikler") or "")
    bolge = _esc(v.get("bolge_mahalle") or "")
    ilce_rengi = _ilce_renk(_ilce_al(v))
    kaynak_etiketi = _esc(_kaynak_etiket(v))
    kaynak_sinif = "kart-kaynak kart-kaynak-zeta" if kaynak_etiketi == "Zeta" else "kart-kaynak"

    # DÜZELTME (17.09.2026, Meltem: "uzmanlık bölgelerim favorilerim zeta
    # portföyleri ve talep ve portföy panosunda da tl sembolü yok"):
    # bu satırlar ham değeri (v.get("max_butce")/v.get("fiyat")) hiç
    # işlemeden, TL eki eklemeden doğrudan basıyordu — _pazar_ilan_kart_
    # html() (FSBO/Startkey İlanları'nın kullandığı, aşağıda) ise AYNI
    # işi _sayi_formatla(...) + " TL" ile yapıyor, o yüzden orada TL
    # hep vardı. Danışmanın KENDİ elle girdiği talep/portföy kayıtlarında
    # bu alan SERBEST METİN (bkz. core/danisman_ortak.py — placeholder
    # "örn. 4.500.000 TL", danışman isterse TL'yi kendi yazar/yazmaz),
    # Zeta Portföyleri gibi Revy senkron kayıtlarında ise TEMİZ SAYISAL
    # bir değer. İkisini AYIRT ETMEDEN Türkçe nokta/virgül temizliği
    # uygulamak riskli (bkz. yukarıdaki _mt_sayi düzeltmesi — aynı
    # sınıf hata) — bu yüzden önce _sayi_ayikla ile "bu zaten temiz bir
    # sayı mı?" diye deneniyor: EVETSE (sayısal/Revy kaynaklı) biçimlenip
    # " TL" ekleniyor; HAYIRSA (danışmanın serbest metni, örn. içinde
    # nokta/TL/harf var) hiç dokunulmadan, yazıldığı gibi gösteriliyor —
    # eskisiyle birebir aynı davranış, geriye dönük hiçbir kayıt bozulmuyor.
    if kayit_tipi == "talep":
        _deger_ham = v.get("max_butce")
        deger_etiket = "Bütçe"
        kaynak_tablo = "alici_talepleri"
    else:
        _deger_ham = v.get("fiyat")
        deger_etiket = "Fiyat"
        kaynak_tablo = "portfoyler"

    _deger_sayisal = _sayi_ayikla(_deger_ham)
    if _deger_sayisal is not None:
        deger = _esc(f"{_sayi_formatla(_deger_sayisal)} TL")
    else:
        deger = _esc(_deger_ham or "-")

    konu = _esc(_html_temizle(v.get("mail_konusu", "")))
    icerik = _esc(_html_temizle(v.get("mail_icerigi", ""))).replace("\n", "<br>")

    # DÜZELTME (13.08.2026): Portal ilanlarının (Revy senkron, zeta1/
    # zeta2) mail içeriği yok — "Mail içeriğini gör" onlar için anlamsız,
    # boş bir kutu açardı. Bunun yerine Revy'nin export ettiği yapılandırılmış
    # alanlar, ÖNEM SIRASINA göre 4 grupta gösteriliyor (rastgele sırayla
    # değil — GD'nin bir ilana bakarken sırayla sorduğu sorular): önce
    # fiyat durumu (değişti mi?), sonra piyasada kalma süresi, sonra
    # fiziksel özellikler, en sonda kullanım durumu. Mail kaynaklı
    # kayıtlarda (Startkey/mail) davranış DEĞİŞMEDİ.
    portal_ilani = _portal_ilani_mi(v)
    if portal_ilani:
        gruplar_html = []

        # 1) FİYAT DURUMU — en önemli sinyal. İlk fiyat varsa VE güncel
        # fiyattan farklıysa, değişim yönü/miktarı/yüzdesi gösteriliyor.
        # İlk fiyat çoğu kayıtta boş (Revy'nin kendi verisinde de öyle) —
        # o zaman bu grup sessizce atlanıyor, boş satır göstermiyoruz.
        fiyat_satirlari = []
        guncel_fiyat_num = _sayi_ayikla(v.get("fiyat"))
        ilk_fiyat_num = _sayi_ayikla(v.get("ilk_fiyat"))
        if ilk_fiyat_num is not None and guncel_fiyat_num is not None and ilk_fiyat_num != guncel_fiyat_num:
            fark = guncel_fiyat_num - ilk_fiyat_num
            yuzde = (fark / ilk_fiyat_num * 100) if ilk_fiyat_num else 0
            yon_ok = "↓" if fark < 0 else "↑"
            yon_renk = "#2b6b3f" if fark < 0 else "#a13c33"  # düşüş=yeşil (alıcı için iyi haber), artış=kırmızı
            fiyat_satirlari.append(
                f'<div class="detay-satir"><span class="detay-etiket">İlk fiyat:</span> '
                f'<span>{_esc(_sayi_formatla(ilk_fiyat_num))} TL</span></div>'
            )
            fiyat_satirlari.append(
                f'<div class="detay-satir"><span class="detay-etiket">Değişim:</span> '
                f'<span style="color:{yon_renk};font-weight:700;">{yon_ok} '
                f'{_esc(_sayi_formatla(abs(fark)))} TL ({yuzde:+.1f}%)</span></div>'
            )
        if fiyat_satirlari:
            gruplar_html.append('<div class="detay-grup">' + "".join(fiyat_satirlari) + '</div>')

        # 2) PİYASADA KALMA SÜRESİ — ne kadardır satılık/kiralık, ne
        # zaman yayınlanmış.
        sure_satirlari = []
        for alan, etiket in [("ilan_tarihi", "İlan tarihi"), ("ilan_suresi", "Yayın süresi (gün)")]:
            deger_ham = v.get(alan)
            if deger_ham not in (None, "", "None"):
                sure_satirlari.append(
                    f'<div class="detay-satir"><span class="detay-etiket">{_esc(etiket)}:</span> '
                    f'<span>{_esc(str(deger_ham))}</span></div>'
                )
        if sure_satirlari:
            gruplar_html.append('<div class="detay-grup">' + "".join(sure_satirlari) + '</div>')

        # 3) FİZİKSEL ÖZELLİKLER — eşleştirme için asıl kullanılacak veri.
        fiziksel_satirlari = []
        for alan, etiket in [
            ("kat", "Bulunduğu kat"), ("m2", "m²"), ("bina_yasi", "Bina yaşı"),
            ("site_icerisinde", "Site içerisinde"), ("esyali", "Eşyalı"), ("mahalle", "Mahalle"),
        ]:
            deger_ham = v.get(alan)
            if deger_ham not in (None, "", "None"):
                fiziksel_satirlari.append(
                    f'<div class="detay-satir"><span class="detay-etiket">{_esc(etiket)}:</span> '
                    f'<span>{_esc(str(deger_ham))}</span></div>'
                )
        if fiziksel_satirlari:
            gruplar_html.append('<div class="detay-grup">' + "".join(fiziksel_satirlari) + '</div>')

        # 4) KULLANIM DURUMU — ayrı grup, satış sürecini etkileyen bilgi
        # (boş/kiracılı/oturan var gibi).
        kullanim_deger = v.get("kullanim_durumu")
        if kullanim_deger not in (None, "", "None"):
            gruplar_html.append(
                '<div class="detay-grup">'
                f'<div class="detay-satir"><span class="detay-etiket">Kullanım durumu:</span> '
                f'<span>{_esc(str(kullanim_deger))}</span></div></div>'
            )

        detay_icerik_html = "".join(gruplar_html) if gruplar_html else '<div class="detay-satir">Ek detay bilgisi yok.</div>'
        detay_blok_html = f"""
      <details class="kart-detay">
        <summary>📋 Detay Bilgilerini Gör</summary>
        {detay_icerik_html}
      </details>"""
    else:
        detay_blok_html = f"""
      <details class="kart-detay">
        <summary>✉ Mail içeriğini gör</summary>
        <div class="detay-konu">{konu}</div>
        <div class="detay-icerik">{icerik}</div>
      </details>"""

    # "İlana Git" linki — SADECE portföy kartlarında (talep/alıcı arayışı
    # kayıtlarının bağlı olacağı bir "ilan" yok, bu alan sadece portfoyler
    # tablosunda anlamlı). 3_Portfoy_Tablosu.py'deki aynı "ilan_linki"
    # sütunu ve "↗ İlana Git" metni kullanılıyor — tutarlılık için.
    # Kartın "üstünde" (başlıktan önce, rozet satırının hemen altında)
    # gösteriliyor ki ilana ihtiyacı olan kullanıcı kartı okumadan önce
    # görsün.
    ilan_linki = v.get("ilan_linki") or ""
    ilan_link_html = ""
    if kayit_tipi == "portfoy" and ilan_linki:
        ilan_linki_esc = _esc(ilan_linki)
        ilan_link_html = (
            f'<a class="kart-ilan-link" href="{ilan_linki_esc}" '
            f'target="_blank" rel="noopener noreferrer">↗ İlana Git</a>'
        )

    yildiz_html = ""
    if favori_destekli:
        kayit_id = v.get("id")
        aktif_sinif = " yildiz-aktif" if favorili_mi else ""
        yildiz_html = (
            f'<span class="kart-yildiz{aktif_sinif}" '
            f'data-tablo="{kaynak_tablo}" data-id="{kayit_id}" '
            f'onclick="favoriToggle(this)" title="Favorilere ekle/çıkar">'
            f'{"★" if favorili_mi else "☆"}</span>'
        )

    # YENİ (13.08.2026): "Son güncelleme" — sadece guncelleme_tarihi
    # dolu olan kayıtlarda görünür (şu an çoğunlukla Zeta Portföyleri —
    # revy_sync.py her senkronda tazeliyor). Mail/manuel Talep-Portföy
    # kayıtlarında bu alan genelde boş, o durumda satır hiç basılmıyor
    # (uydurma bir tarih göstermek yerine sessizce atlanıyor).
    guncelleme_str = _guncelleme_saat_kisalt(v.get("guncelleme_tarihi"))
    guncelleme_satiri = (
        f'<div class="kart-guncelleme">↻ Son güncelleme: {_esc(guncelleme_str)}</div>'
        if guncelleme_str else ""
    )

    return f"""
    <div class="kart" style="--dist-color:{ilce_rengi}">
      <div class="kart-ust">
        <span class="rozet" style="background:{bg};color:{fg}">{_esc(islem)}</span>
        <div style="display:flex;align-items:center;gap:8px;">
          <span class="kart-tarih">{tarih}</span>
          {yildiz_html}
        </div>
      </div>
      {ilan_link_html}
      <div class="kart-baslik">{ozet or mulk}</div>
      <div class="kart-alt">{bolge + ' · ' if bolge else ''}{mulk} · {oda}</div>
      <div class="kart-deger">{deger_etiket}: <b>{deger}</b></div>
      <div class="kart-alt-satir">
        <span class="kart-danisman">👤 {danisman}{kopru_notu}</span>
        <span class="{kaynak_sinif}">{kaynak_etiketi}</span>
      </div>{guncelleme_satiri}{detay_blok_html}
    </div>
    """


def pano_html_olustur(
    kayitlar, pano_basligi, kayit_tipi="talep",
    favori_destekli=False, favori_set=None,
    supabase_url=None, supabase_anon_key=None, mevcut_kullanici=None,
    baslik_goster=True,
    gorunum="alfabetik", onceliklu_ilceler=None,
):
    """
    gorunum (05.11.2026): "alfabetik" (varsayılan — bugünkü A-Z görünüm,
    HİÇ DEĞİŞMEDİ) | "bolgeler" ("Bölge Odaları": 6 bölge kutusu, ilçe
    satırına basınca o ilçenin kartları açılır; core/bolge_pano.py).
    onceliklu_ilceler: bölgeler görünümünde ★ ile işaretlenip bölge içinde
    öne alınacak ilçeler (danışmanın uzmanlık bölgeleri).

    kayitlar: dict listesi (Supabase satırları)
    kayit_tipi: "talep" | "portfoy"

    baslik_goster (DÜZELTME 12.08.2026): Varsayılan True — geriye dönük
    uyumluluk için. Danışman Panosu'nun UYGULAMA İÇİ ekranları (Talep/
    Portföy Panosu, Favoriler, Uzmanlık Bölgelerim) artık kendi başlığını
    Streamlit topbar'ında gösteriyor, bu yüzden bu sayfalar ARTIK
    baslik_goster=False GEÇİYOR — iframe içinde ikinci bir başlık tekrar
    etmesin diye. `pano_export_butonu_goster()` (bağımsız/indirilebilir
    HTML dosyası — 3_Talep_Tablosu.py/3_Portfoy_Tablosu.py'den) HİÇBİR
    ŞEY DEĞİŞTİRMEDEN varsayılan True'yu kullanmaya devam ediyor, çünkü o
    dosya uygulamanın topbar'ı OLMADAN, tek başına açılıyor — kendi
    başlığına ihtiyacı var.

    favori_destekli=True verilirse, her kartın üzerinde tıklanabilir bir
    ⭐ yıldız render edilir. Tıklanınca, Streamlit'e HİÇ UĞRAMADAN,
    tarayıcıdan doğrudan Supabase'e (anon/publishable key ile, İlan
    Vitrini'ndeki mantıkla aynı) yazılır — çünkü bu HTML bir iframe
    içinde (components.html) render edildiği için Python tarafıyla
    canlı konuşamaz.

    Bu parametre statik export/paylaşım linkinde (Pano_Goruntule,
    export_butonu_goster) HİÇ kullanılmaz — orada favori_destekli
    varsayılan olarak False kalır, yıldız hiç görünmez, davranış
    öncekiyle birebir aynı kalır.

    favori_set: {(kaynak_tablo, kayit_id), ...} — mevcut_kullanici'nin
    o an favorilediği kayıtların kümesi (hangi yıldızların dolu
    başlayacağını belirler).
    """
    gruplar = {}
    for v in kayitlar:
        ilce = _ilce_al(v)
        gruplar.setdefault(ilce, []).append(v)

    sirali_ilceler = sorted(gruplar.keys(), key=lambda x: (x == "Diğer", x))
    mevcut_harfler = {_harf_al(ilce) for ilce in sirali_ilceler}

    nav_parcalari = []
    for harf in TURK_ALFABE:
        if harf in mevcut_harfler:
            nav_parcalari.append(
                f'<a href="javascript:void(0)" class="harf aktif" '
                f'onclick="panoyaKaydir(\'{harf}\'); return false;">{harf}</a>'
            )
        else:
            nav_parcalari.append(f'<span class="harf pasif">{harf}</span>')
    nav_html = "\n".join(nav_parcalari)

    favori_set = favori_set or set()
    kaynak_tablo_adi = "alici_talepleri" if kayit_tipi == "talep" else "portfoyler"

    bolge_modu = (gorunum == "bolgeler")
    bolge_css = bolge_js = bolgeler_html_hazir = ""
    if bolge_modu:
        from core import bolge_pano
        from core.guncellik import zaman_coz
        from datetime import timezone, timedelta
        _esik = datetime.now(timezone.utc) - timedelta(hours=24)

        def _yeni_mi(v):
            t = zaman_coz(v.get("kayit_tarihi"))
            return bool(t and t >= _esik)

        _bolge_gruplari = {
            ilce: [{
                "islem": _islem_tipi_norm(v),
                "yeni": _yeni_mi(v),
                "html": _kart_html(
                    v, kayit_tipi,
                    favori_destekli=favori_destekli,
                    favorili_mi=(kaynak_tablo_adi, v.get("id")) in favori_set,
                ),
            } for v in liste]
            for ilce, liste in gruplar.items()
        }
        nav_html, bolgeler_html_hazir = bolge_pano.govde_olustur(
            _bolge_gruplari, kayit_tipi, onceliklu_ilceler)
        bolge_css, bolge_js = bolge_pano.CSS, bolge_pano.JS

    bolumler = []
    onceki_harf = None
    for ilce in ([] if bolge_modu else sirali_ilceler):
        harf = _harf_al(ilce)
        veri_harf = f'data-harf-ilk="{harf}"' if harf != onceki_harf else ""
        onceki_harf = harf
        kayitlar_bu_ilce = gruplar[ilce]
        kartlar = "\n".join(
            _kart_html(
                v, kayit_tipi,
                favori_destekli=favori_destekli,
                favorili_mi=(kaynak_tablo_adi, v.get("id")) in favori_set,
            )
            for v in kayitlar_bu_ilce
        )
        bolumler.append(f"""
        <div class="ilce-bolum" {veri_harf}>
          <h2 class="ilce-baslik">{_esc(ilce)} <span class="ilce-sayi">({len(kayitlar_bu_ilce)})</span></h2>
          <div class="kart-grid">{kartlar}</div>
        </div>
        """)
    bolumler_html = bolgeler_html_hazir if bolge_modu else "\n".join(bolumler)

    tarih_str = datetime.now().strftime("%d.%m.%Y %H:%M")
    toplam = len(kayitlar)

    favori_js = ""
    if favori_destekli and supabase_url and supabase_anon_key:
        _url_js = supabase_url.rstrip("/")
        _kullanici_js = json.dumps(mevcut_kullanici or "")
        favori_js = f"""
function favoriToggle(el) {{
  var tablo = el.getAttribute('data-tablo');
  var id = el.getAttribute('data-id');
  var kullanici = {_kullanici_js};
  var aktif = el.classList.contains('yildiz-aktif');
  var basliklar = {{
    'apikey': '{supabase_anon_key}',
    'Authorization': 'Bearer {supabase_anon_key}',
    'Content-Type': 'application/json'
  }};
  if (!aktif) {{
    basliklar['Prefer'] = 'resolution=merge-duplicates';
    fetch('{_url_js}/rest/v1/favoriler', {{
      method: 'POST', headers: basliklar,
      body: JSON.stringify({{kullanici: kullanici, kaynak_tablo: tablo, kayit_id: parseInt(id)}})
    }}).then(function(r) {{
      if (r.ok) {{ el.classList.add('yildiz-aktif'); el.textContent = '★'; }}
    }});
  }} else {{
    var q = '{_url_js}/rest/v1/favoriler?kullanici=eq.' + encodeURIComponent(kullanici) +
            '&kaynak_tablo=eq.' + encodeURIComponent(tablo) + '&kayit_id=eq.' + id;
    fetch(q, {{ method: 'DELETE', headers: basliklar }}).then(function(r) {{
      if (r.ok) {{ el.classList.remove('yildiz-aktif'); el.textContent = '☆'; }}
    }});
  }}
}}
"""

    html = f"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{_esc(pano_basligi)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@600;700;800&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
  :root {{
    --cream:{CREAM}; --cream-2:{CREAM_2}; --card:{CARD_BG}; --ink:{INK}; --ink-soft:{MUTED};
    --navy:{NAVY}; --navy-soft:{NAVY_SOFT}; --gold:{GOLD}; --sage:{SAGE};
    --border:{BORDER}; --border-strong:{BORDER_STRONG};
    --shadow:0 1px 2px rgba(43,39,31,.04),0 8px 22px rgba(43,39,31,.07);
    --shadow-hover:0 3px 8px rgba(43,39,31,.07),0 18px 36px rgba(43,39,31,.12);
  }}
  * {{ box-sizing: border-box; }}
  html {{ scroll-behavior: smooth; }}
  body {{
    margin: 0; font-family: 'Inter', sans-serif;
    background: var(--cream); color: var(--ink); min-height: 100vh;
  }}
  header {{
    max-width: 1280px; margin: 0 auto; padding: 16px 26px 14px;
  }}
  /* DÜZELTME (12.08.2026 — başlık hiyerarşisi birleştirmesi): h1 artık
     KOŞULLU (baslik_goster parametresi). Danışman Panosu'nun uygulama
     içi ekranlarında (Talep/Portföy Panosu, Favoriler, Uzmanlık
     Bölgelerim) h1 gizleniyor — o ekranlarda başlık artık Streamlit
     topbar'ında tek kaynak olarak duruyor, burada tekrar ETMİYOR.
     Bağımsız/indirilebilir dışa aktarım (pano_export_butonu_goster,
     3_Talep_Tablosu.py/3_Portfoy_Tablosu.py) DEĞİŞMEDİ — o hâlâ kendi
     h1'ini gösteriyor, çünkü uygulama topbar'ı olmadan tek başına
     açılıyor. İki duruma göre .meta de iki farklı görünüm alıyor:
     h1 VARSA normal alt-bilgi (13px), h1 YOKSA "mini başlık" (küçük,
     büyük harf, harf aralıklı — mockup'ta onaylanan stil). */
  header h1 {{
    font-family: 'Montserrat', sans-serif; font-size: 27px; font-weight: 800;
    color: var(--navy); margin: 0 0 6px 0; letter-spacing: -.01em;
  }}
  header .meta {{ margin: 0; color: var(--ink-soft); font-size: 13px; }}
  header .meta.meta-tek {{
    font-size: 11px; font-weight: 700;
    text-transform: uppercase; letter-spacing: .04em;
  }}
  nav.harfler {{
    position: sticky; top: 0; z-index: 10;
    background: rgba(243,244,246,0.92); backdrop-filter: blur(6px);
    border-bottom: 1px solid var(--border);
    padding: 10px 26px; display: flex; flex-wrap: wrap; gap: 4px;
  }}
  nav.harfler .harf {{
    display: inline-flex; align-items:center; justify-content:center;
    width: 27px; height: 27px; border-radius: 8px; font-size: 12.5px;
    font-weight: 700; font-family: 'Montserrat', sans-serif;
  }}
  nav.harfler .harf.aktif {{
    background: var(--card); color: var(--navy); text-decoration: none;
    cursor: pointer; border: 1px solid var(--border-strong); box-shadow: var(--shadow);
    transition: transform .12s ease, box-shadow .12s ease, background .12s ease;
  }}
  nav.harfler .harf.aktif:hover {{ background: var(--gold); color: #fff; transform: translateY(-1px); box-shadow: var(--shadow-hover); }}
  nav.harfler .harf.pasif {{ color: var(--border-strong); }}
  main {{ max-width: 1280px; margin: 0 auto; padding: 24px 26px 70px; }}
  .ilce-bolum {{ margin-bottom: 36px; scroll-margin-top: 76px; }}
  .ilce-baslik {{
    font-family: 'Montserrat', sans-serif; font-size: 16px; font-weight: 700;
    color: var(--navy); display: flex; align-items: baseline; gap: 8px;
    border-bottom: 2px solid var(--gold); padding-bottom: 8px; margin-bottom: 16px;
  }}
  .ilce-sayi {{ font-weight: 500; color: var(--ink-soft); font-size: 13px; font-family: 'Inter', sans-serif; }}
  .kart-grid {{
    display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
    gap: 16px;
  }}
  .kart {{
    background: var(--card); border: 1px solid var(--border);
    border-left: 5px solid var(--dist-color, var(--navy));
    border-radius: 14px; padding: 16px 18px; box-shadow: var(--shadow);
    transition: transform .15s ease, box-shadow .15s ease;
  }}
  .kart:hover {{ transform: translateY(-3px); box-shadow: var(--shadow-hover); }}
  .kart-ust {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 9px; }}
  .rozet {{ font-size: 11px; font-weight: 700; padding: 4px 10px; border-radius: 99px; }}
  .kart-tarih {{ font-size: 11px; color: var(--ink-soft); }}
  .kart-baslik {{
    font-family: 'Montserrat', sans-serif; font-weight: 700; font-size: 14.5px;
    color: var(--navy); margin-bottom: 5px; line-height: 1.35;
  }}
  .kart-alt {{ font-size: 12.5px; color: var(--ink-soft); margin-bottom: 7px; }}
  .kart-deger {{ font-size: 13.5px; margin-bottom: 4px; }}
  .kart-deger b {{ color: var(--navy); }}
  .kart-alt-satir {{
    display: flex; justify-content: space-between; align-items: center;
    margin-bottom: 9px;
  }}
  .kart-guncelleme {{
    font-size: 10.5px; color: var(--ink-soft); opacity: .75;
    margin: -4px 0 9px 0;
  }}
  .kart-danisman {{ font-size: 12.5px; color: var(--ink-soft); }}
  .kart-kopru-notu {{ font-size: 11px; font-style: italic; color: var(--gold); font-weight: 600; }}
  .kart-kaynak {{
    font-size: 10px; font-weight: 700; color: var(--ink-soft);
    background: var(--cream-2); border: 1px solid var(--border);
    padding: 2px 8px; border-radius: 20px; letter-spacing: .02em;
  }}
  .kart-kaynak-zeta {{
    color: var(--navy); border-color: var(--navy);
    background: #EAF0FB;
  }}
  .kart-yildiz {{
    cursor: pointer; font-size: 17px; color: var(--border-strong);
    line-height: 1; user-select: none; transition: transform .12s ease, color .12s ease;
  }}
  .kart-yildiz:hover {{ transform: scale(1.15); }}
  .kart-yildiz.yildiz-aktif {{ color: var(--gold); }}
  .kart-ilan-link {{
    display: inline-flex; align-items: center; gap: 4px;
    font-size: 11px; font-weight: 700; color: var(--navy);
    background: var(--cream-2); border: 1px solid var(--border);
    padding: 3px 10px; border-radius: 20px; text-decoration: none;
    margin-bottom: 8px; width: fit-content;
  }}
  .kart-ilan-link:hover {{ background: var(--gold); color: #fff; border-color: var(--gold); }}
  .kart-detay summary {{
    cursor: pointer; font-size: 12.5px; color: var(--navy); font-weight: 600;
    padding-top: 8px; border-top: 1px dashed var(--border);
    list-style: none;
  }}
  .kart-detay summary::-webkit-details-marker {{ display: none; }}
  .kart-detay summary:hover {{ color: var(--gold); }}
  .kart-detay[open] summary {{ margin-bottom: 8px; }}
  .detay-konu {{ font-size: 12.5px; font-weight: 700; margin-bottom: 5px; color: var(--navy); }}
  .detay-icerik {{
    font-size: 12.5px; color: var(--ink); line-height: 1.55;
    background: var(--cream-2); border-radius: 8px; padding: 10px 12px;
  }}
  /* Portal ilanı detay satırları — mail içeriği kutusuyla aynı zemin,
     ama tek tek etiket:değer satırları olarak (13.08.2026). */
  .detay-satir {{
    font-size: 12.5px; color: var(--ink); line-height: 1.7;
    background: var(--cream-2); border-radius: 8px; padding: 4px 12px;
  }}
  .detay-satir:first-child {{ border-radius: 8px 8px 0 0; padding-top: 10px; }}
  .detay-satir:last-child {{ border-radius: 0 0 8px 8px; padding-bottom: 10px; }}
  .detay-etiket {{ color: var(--ink-soft); font-weight: 600; }}
  /* Detay grupları (fiyat durumu / piyasa süresi / fiziksel / kullanım)
     arasında görsel nefes payı — hangi bilginin hangi soruya cevap
     verdiği net ayrışsın diye (13.08.2026). */
  .detay-grup {{ margin-bottom: 6px; }}
  .detay-grup:last-child {{ margin-bottom: 0; }}
  @media (max-width: 640px) {{
    header, main, nav.harfler {{ padding-left: 16px; padding-right: 16px; }}
    /* DÜZELTME: header h1 sabit 27px'ti, ekran genişliğinden bağımsız
       — mobilde uzun başlıklar ("Uzmanlık Bölgem Talepleri" gibi) 2
       satıra düşüp ekranın büyük bir kısmını kaplıyordu. */
    header {{ padding-top: 14px; padding-bottom: 10px; }}
    header h1 {{ font-size: 19px; line-height: 1.25; }}
    header .meta {{ font-size: 11.5px; }}
    header .meta.meta-tek {{ font-size: 10px; }}

    /* DÜZELTME (mobil A-Z sıkılaştırma, 09.08.2026): flex-wrap ile 29
       harf mobilde 3-4 satıra yayılıp gerçek kayıtlara ulaşmayı
       geciktiriyordu. Mobilde TEK YATAY satıra sabitlenip yana
       kaydırılabilir hale getiriliyor — masaüstü davranışı (flex-wrap,
       çok satırlı) bu media query dışında olduğu için değişmiyor. */
    nav.harfler {{
      flex-wrap: nowrap;
      overflow-x: auto;
      -webkit-overflow-scrolling: touch;
      scrollbar-width: none;
    }}
    nav.harfler::-webkit-scrollbar {{ display: none; }}
    nav.harfler .harf {{ flex-shrink: 0; }}
  }}
{bolge_css}
</style>
</head>
<body>
<header>
  {"" if not baslik_goster else f'<h1>{_esc(pano_basligi)}</h1>'}
  <div class="meta{'' if baslik_goster else ' meta-tek'}">Oluşturulma: {tarih_str} &middot; Toplam kayıt: {toplam} &middot; {(str(len(sirali_ilceler)) + ' ilçe') if not bolge_modu else '6 bölge'}</div>
</header>
{nav_html if bolge_modu else f'<nav class="harfler">{nav_html}</nav>'}
<main>
{bolumler_html}
</main>
<script>
function panoyaKaydir(harf) {{
  var hedef = document.querySelector('[data-harf-ilk="' + harf + '"]');
  if (!hedef) return;
  var nav = document.querySelector('nav.harfler');
  var navYuksekligi = nav ? nav.offsetHeight : 0;
  var hedefKonum = hedef.getBoundingClientRect().top + window.pageYOffset - navYuksekligi - 12;
  window.scrollTo({{ top: hedefKonum, behavior: 'smooth' }});
}}
{favori_js}
{bolge_js}
</script>
</body>
</html>"""

    buffer = BytesIO(html.encode("utf-8"))
    buffer.seek(0)
    return buffer


def ilan_no_cikar(ilan_linki):
    """Portal ilan linkinin sonundaki ilan numarasını döner (örn.
    '.../ilan/emlak-...-kiralik-daire-1344288155/detay' -> '1344288155').
    09.10.2026 (Meltem: "link değil ilan numarası... ilan no belliyse kişi
    kendi Revy'deki 'ilandan kalkanlar'dan bulur"). Revy'nin kendi UUID'li
    detay linklerinde (revy.com.tr/app/portfoy/detay/<uuid>) ilan no
    bulunmaz — o durumda None döner ve kartta hiçbir şey gösterilmez."""
    import re as _re
    from urllib.parse import urlparse as _urlparse
    try:
        u = _urlparse(str(ilan_linki or "").strip())
    except Exception:
        return None
    if not u.netloc or "revy.com.tr" in u.netloc.lower():
        return None
    adaylar = _re.findall(r"(?:^|[/\-_=])(\d{7,12})(?=$|[/\-_?#&])", u.path + ("?" + u.query if u.query else ""))
    return adaylar[-1] if adaylar else None


def _pazar_ilan_kart_html(v, telefon_kutusu=False):
    """izmir_pazar_ilanlar satırı için kart HTML'i — Danışman FSBO
    İlanları / Danışman Startkey İlanları ekranları için (30.08.2026).

    _kart_html()'den KASITLI OLARAK AYRI: bu tablo Zeta'nın kendi talep/
    portföy kayıtları değil, dışarıdan (mülk sahibinden veya rakip
    ofislerden) taranan piyasa ilanları — favori/danışman-sahipliği gibi
    kavramlar burada anlamsız. Bunun yerine "İlana Git" linki ve
    ofis/ilan kaynağı rozeti öne çıkıyor."""
    islem = (v.get("islem_tipi") or "").strip()
    bg, fg = _rozet_renk(islem)
    ilce_rengi = _ilce_renk(_ilce_al(v))

    # 07.10.2026 (Meltem: "bugün için bildirim geldi ama kartta tarih 28
    # Eylül"): kartta görünen tarih Revy'nin İLAN TARİHİ; bildirimdeki
    # "bugün yeni" ise ilanı BİZİM sistemimizin ilk gördüğü gün
    # (ilk_gorulme_tarihi). İkisi farklıysa (Revy ilanı geç yansıtmış) kart
    # iki tarihi de açıkça etiketler — "bugün yeni" ile 28 Eylül çelişki
    # gibi görünmesin.
    _ilan_t = str(v.get("ilan_tarihi") or "")[:10]
    _gorulme_t = str(v.get("ilk_gorulme_tarihi") or "")[:10]

    def _gg_aa_yyyy(t):
        try:
            return f"{t[8:10]}.{t[5:7]}.{t[0:4]}"
        except Exception:
            return t

    if _ilan_t and _gorulme_t and _ilan_t != _gorulme_t:
        tarih = (
            _esc(f"İlan tarihi: {_gg_aa_yyyy(_ilan_t)}") + "<br>"
            + _esc(f"Sistemde: {_gg_aa_yyyy(_gorulme_t)}")
        )
    else:
        tarih = _esc(_gg_aa_yyyy(_ilan_t) if _ilan_t else "")

    # 07.10.2026 (Meltem: "Sadece söz ve kart etiketi"): sistemin ilk gördüğü
    # gün ile ilan tarihi arasında 7 günden fazla varsa ("Revy geç yansıttı"
    # ya da eski ilan yeniden listelendi) kart bunu açıkça yazar. İlan
    # gizlenmez/elenmez — yalnızca etiket.
    try:
        from datetime import date as _date
        _fark = (_date.fromisoformat(_gorulme_t) - _date.fromisoformat(_ilan_t)).days
    except Exception:
        _fark = 0
    if _fark > 7:
        tarih += (
            '<br><span style="color:#b45309;font-weight:600">'
            + _esc(f"{_fark} gün önce girilmiş")
            + "</span>"
        )
    mulk_turu = str(v.get("mulk_turu") or "").strip()
    mulk_tipi = str(v.get("mulk_tipi") or "").strip()
    oda = str(v.get("oda_sayisi") or "").strip()
    baslik = _esc(" · ".join(x for x in [mulk_turu, oda] if x) or mulk_tipi or "Belirsiz")
    mahalle = str(v.get("mahalle") or "").strip()
    alt_parcalar = [p for p in [mulk_tipi, oda] if p]
    alt_satir = _esc((mahalle + " · " if mahalle else "") + " · ".join(alt_parcalar))

    fiyat = _sayi_ayikla(v.get("fiyat"))
    birim = _sayi_ayikla(v.get("birim_fiyat"))
    if fiyat is not None:
        deger = f"{_sayi_formatla(fiyat)} TL"
        if birim:
            deger += (
                f' <span style="font-weight:400;color:var(--ink-soft);">'
                f'({_sayi_formatla(birim)} TL/m²)</span>'
            )
    else:
        deger = "-"

    ofis = _esc(str(v.get("ofis") or "").strip())
    kaynak = _esc(str(v.get("ilan_kaynagi") or "").strip())
    kaynak_etiketi = ofis or kaynak or "-"
    ilan_sahibi = _esc(str(v.get("talep_eden_danisan") or "").strip())

    ilan_linki = v.get("ilan_linki") or ""
    ilan_link_html = ""
    if ilan_linki:
        ilan_link_html = (
            f'<a class="kart-ilan-link" href="{_esc(ilan_linki)}" '
            f'target="_blank" rel="noopener noreferrer">↗ İlana Git</a>'
        )
    _no = ilan_no_cikar(ilan_linki)
    if _no:
        ilan_link_html += (
            f'<span class="kart-ilan-no">İlan No: <b>{_esc(_no)}</b>'
            f'<button type="button" class="kart-kopyala" onclick="ilanNoKopyala(this,\'{_esc(_no)}\')">No kopyala</button></span>'
        )
    if ilan_link_html:
        ilan_link_html = f'<div class="kart-ilan-satir">{ilan_link_html}</div>'

    durum_notu = (
        ' <span class="kart-kopru-notu">(Yayından kalkmış)</span>'
        if v.get("aktif") is False else ""
    )

    detay_satirlari = []
    for alan, etiket in [
        ("kat", "Bulunduğu kat"), ("m2", "m²"), ("bina_yasi", "Bina yaşı"),
        ("site_icerisinde", "Site içerisinde"), ("esyali", "Eşyalı"),
        ("kullanim_durumu", "Kullanım durumu"), ("ilan_suresi", "Yayın süresi (gün)"),
    ]:
        deger_ham = v.get(alan)
        if deger_ham not in (None, "", "None"):
            detay_satirlari.append(
                f'<div class="detay-satir"><span class="detay-etiket">{_esc(etiket)}:</span> '
                f'<span>{_esc(str(deger_ham))}</span></div>'
            )
    if v.get("yayindan_kalkis_tarihi"):
        detay_satirlari.append(
            f'<div class="detay-satir"><span class="detay-etiket">Yayından kalkış:</span> '
            f'<span>{_esc(str(v.get("yayindan_kalkis_tarihi")))}</span></div>'
        )
    detay_icerik_html = (
        "".join(detay_satirlari) if detay_satirlari
        else '<div class="detay-satir">Ek detay bilgisi yok.</div>'
    )
    detay_blok_html = f"""
      <details class="kart-detay">
        <summary>📋 Detay Bilgilerini Gör</summary>
        <div class="detay-grup">{detay_icerik_html}</div>
      </details>"""

    tel_html = ""
    if telefon_kutusu and ilan_linki:
        tel_html = (
            '<div class="kart-tel">'
            '<input type="tel" inputmode="tel" autocomplete="off" class="kart-tel-input" '
            'placeholder="📞 Revy\'den kopyaladığın numarayı yapıştır" '
            'oninput="telGirdi(this)" onpaste="telGirdi(this,true)">'
            '<div class="kart-tel-durum"></div></div>'
        )

    return f"""
    <div class="kart" data-link="{_esc(ilan_linki)}" style="--dist-color:{ilce_rengi}">
      <div class="kart-ust">
        <span class="rozet" style="background:{bg};color:{fg}">{_esc(islem or "Belirsiz")}</span>
        <span class="kart-tarih" style="text-align:right">{tarih}</span>
      </div>
      {ilan_link_html}
      <div class="kart-baslik">{baslik}{durum_notu}</div>
      <div class="kart-alt">{alt_satir}</div>
      <div class="kart-deger">Fiyat: <b>{deger}</b></div>
      <div class="kart-alt-satir">
        <span class="kart-danisman">{('👤 ' + ilan_sahibi) if ilan_sahibi else ''}</span>
        <span class="kart-kaynak">{kaynak_etiketi}</span>
      </div>{tel_html}{detay_blok_html}
    </div>"""


def pazar_ilan_pano_html_olustur(kayitlar, pano_basligi, baslik_goster=False, telefon_kutusu=False):
    """Danışman FSBO İlanları / Danışman Startkey İlanları ekranları için
    izmir_pazar_ilanlar satırlarından, pano_html_olustur ile GÖRSEL
    OLARAK BİREBİR AYNI (aynı CSS/A-Z ilçe navigasyonu/kart-grid düzeni)
    bir HTML pano üretir — ama favori_destekli desteği YOK (bu dış pazar
    verisi, favorilemenin bir anlamı yok).

    kayitlar: izmir_pazar_ilanlar tablosundan gelen dict listesi (marka'ya
    ve etkin ilçe kümesine göre önceden filtrelenmiş olmalı — bu fonksiyon
    kendisi hiçbir filtreleme yapmaz).

    NOT: CSS bloğu bilerek pano_html_olustur'dakiyle AYNI ama AYRI olarak
    tutuluyor (paylaşılan bir _pano_stil_bloku() helper'ına çıkarılmadı) —
    amaç, hâlâ üretimde/canlıda çalışan ve test edilmiş pano_html_olustur'a
    hiç dokunmamak. İki blok birbirinden ayrışmaya başlayıp bakımı
    zorlaştırırsa, ileride ortak bir helper'a taşınabilir.
    """
    gruplar = {}
    for v in kayitlar:
        ilce = _ilce_al(v)
        gruplar.setdefault(ilce, []).append(v)

    sirali_ilceler = sorted(gruplar.keys(), key=lambda x: (x == "Diğer", x))
    mevcut_harfler = {_harf_al(ilce) for ilce in sirali_ilceler}

    nav_parcalari = []
    for harf in TURK_ALFABE:
        if harf in mevcut_harfler:
            nav_parcalari.append(
                f'<a href="javascript:void(0)" class="harf aktif" '
                f'onclick="panoyaKaydir(\'{harf}\'); return false;">{harf}</a>'
            )
        else:
            nav_parcalari.append(f'<span class="harf pasif">{harf}</span>')
    nav_html = "\n".join(nav_parcalari)

    bolumler = []
    onceki_harf = None
    for ilce in sirali_ilceler:
        harf = _harf_al(ilce)
        veri_harf = f'data-harf-ilk="{harf}"' if harf != onceki_harf else ""
        onceki_harf = harf
        kayitlar_bu_ilce = gruplar[ilce]
        kartlar = "\n".join(_pazar_ilan_kart_html(v, telefon_kutusu) for v in kayitlar_bu_ilce)
        bolumler.append(f"""
        <div class="ilce-bolum" {veri_harf}>
          <h2 class="ilce-baslik">{_esc(ilce)} <span class="ilce-sayi">({len(kayitlar_bu_ilce)})</span></h2>
          <div class="kart-grid">{kartlar}</div>
        </div>
        """)
    bolumler_html = "\n".join(bolumler)

    tarih_str = datetime.now().strftime("%d.%m.%Y %H:%M")
    toplam = len(kayitlar)

    html = f"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{_esc(pano_basligi)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@600;700;800&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
  :root {{
    --cream:{CREAM}; --cream-2:{CREAM_2}; --card:{CARD_BG}; --ink:{INK}; --ink-soft:{MUTED};
    --navy:{NAVY}; --navy-soft:{NAVY_SOFT}; --gold:{GOLD}; --sage:{SAGE};
    --border:{BORDER}; --border-strong:{BORDER_STRONG};
    --shadow:0 1px 2px rgba(43,39,31,.04),0 8px 22px rgba(43,39,31,.07);
    --shadow-hover:0 3px 8px rgba(43,39,31,.07),0 18px 36px rgba(43,39,31,.12);
  }}
  * {{ box-sizing: border-box; }}
  html {{ scroll-behavior: smooth; }}
  body {{
    margin: 0; font-family: 'Inter', sans-serif;
    background: var(--cream); color: var(--ink); min-height: 100vh;
  }}
  header {{
    max-width: 1280px; margin: 0 auto; padding: 16px 26px 14px;
  }}
  header h1 {{
    font-family: 'Montserrat', sans-serif; font-size: 27px; font-weight: 800;
    color: var(--navy); margin: 0 0 6px 0; letter-spacing: -.01em;
  }}
  header .meta {{ margin: 0; color: var(--ink-soft); font-size: 13px; }}
  header .meta.meta-tek {{
    font-size: 11px; font-weight: 700;
    text-transform: uppercase; letter-spacing: .04em;
  }}
  nav.harfler {{
    position: sticky; top: 0; z-index: 10;
    background: rgba(243,244,246,0.92); backdrop-filter: blur(6px);
    border-bottom: 1px solid var(--border);
    padding: 10px 26px; display: flex; flex-wrap: wrap; gap: 4px;
  }}
  nav.harfler .harf {{
    display: inline-flex; align-items:center; justify-content:center;
    width: 27px; height: 27px; border-radius: 8px; font-size: 12.5px;
    font-weight: 700; font-family: 'Montserrat', sans-serif;
  }}
  nav.harfler .harf.aktif {{
    background: var(--card); color: var(--navy); text-decoration: none;
    cursor: pointer; border: 1px solid var(--border-strong); box-shadow: var(--shadow);
    transition: transform .12s ease, box-shadow .12s ease, background .12s ease;
  }}
  nav.harfler .harf.aktif:hover {{ background: var(--gold); color: #fff; transform: translateY(-1px); box-shadow: var(--shadow-hover); }}
  nav.harfler .harf.pasif {{ color: var(--border-strong); }}
  main {{ max-width: 1280px; margin: 0 auto; padding: 24px 26px 70px; }}
  .ilce-bolum {{ margin-bottom: 36px; scroll-margin-top: 76px; }}
  .ilce-baslik {{
    font-family: 'Montserrat', sans-serif; font-size: 16px; font-weight: 700;
    color: var(--navy); display: flex; align-items: baseline; gap: 8px;
    border-bottom: 2px solid var(--gold); padding-bottom: 8px; margin-bottom: 16px;
  }}
  .ilce-sayi {{ font-weight: 500; color: var(--ink-soft); font-size: 13px; font-family: 'Inter', sans-serif; }}
  .kart-grid {{
    display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
    gap: 16px;
  }}
  .kart {{
    background: var(--card); border: 1px solid var(--border);
    border-left: 5px solid var(--dist-color, var(--navy));
    border-radius: 14px; padding: 16px 18px; box-shadow: var(--shadow);
    transition: transform .15s ease, box-shadow .15s ease;
  }}
  .kart:hover {{ transform: translateY(-3px); box-shadow: var(--shadow-hover); }}
  .kart-ust {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 9px; }}
  .rozet {{ font-size: 11px; font-weight: 700; padding: 4px 10px; border-radius: 99px; }}
  .kart-tarih {{ font-size: 11px; color: var(--ink-soft); }}
  .kart-baslik {{
    font-family: 'Montserrat', sans-serif; font-weight: 700; font-size: 14.5px;
    color: var(--navy); margin-bottom: 5px; line-height: 1.35;
  }}
  .kart-alt {{ font-size: 12.5px; color: var(--ink-soft); margin-bottom: 7px; }}
  .kart-deger {{ font-size: 13.5px; margin-bottom: 4px; }}
  .kart-deger b {{ color: var(--navy); }}
  .kart-alt-satir {{
    display: flex; justify-content: space-between; align-items: center;
    margin-bottom: 9px;
  }}
  .kart-danisman {{ font-size: 12.5px; color: var(--ink-soft); }}
  .kart-kopru-notu {{ font-size: 11px; font-style: italic; color: var(--gold); font-weight: 600; }}
  .kart-kaynak {{
    font-size: 10px; font-weight: 700; color: var(--ink-soft);
    background: var(--cream-2); border: 1px solid var(--border);
    padding: 2px 8px; border-radius: 20px; letter-spacing: .02em;
  }}
  .kart-ilan-link {{
    display: inline-flex; align-items: center; gap: 4px;
    font-size: 11px; font-weight: 700; color: var(--navy);
    background: var(--cream-2); border: 1px solid var(--border);
    padding: 3px 10px; border-radius: 20px; text-decoration: none;
    margin-bottom: 8px; width: fit-content;
  }}
  .kart-ilan-link:hover {{ background: var(--gold); color: #fff; border-color: var(--gold); }}
  .kart-tel {{ margin:2px 0 10px; }}
  .kart-tel-input {{
    width:100%; font:inherit; font-size:13px; padding:8px 10px; color:var(--ink);
    background:#fff; border:1px solid var(--border-strong); border-radius:8px;
  }}
  .kart-tel-input:focus {{ outline:2px solid var(--gold); outline-offset:0; }}
  .kart-tel-input[readonly] {{ background:var(--cream-2); font-weight:700; color:var(--navy); }}
  .kart-tel-durum {{ font-size:11.5px; margin-top:4px; min-height:14px; color:var(--ink-soft); }}
  .kart-tel-durum.ok {{ color:#2f7d4f; font-weight:700; }}
  .kart-tel-durum.hata {{ color:#b42318; font-weight:600; }}
  .kart-ilan-satir {{ display:flex; flex-wrap:wrap; align-items:center; gap:6px 10px; margin-bottom:8px; }}
  .kart-ilan-satir .kart-ilan-link {{ margin-bottom:0; }}
  .kart-ilan-no {{ font-size:12px; color:var(--ink-soft); display:inline-flex; align-items:center; gap:6px; }}
  .kart-ilan-no b {{ color:var(--navy); letter-spacing:.02em; user-select:all; }}
  .kart-kopyala {{
    font:inherit; font-size:11px; font-weight:700; color:var(--navy); cursor:pointer;
    background:var(--cream-2); border:1px solid var(--border); border-radius:20px; padding:3px 10px;
  }}
  .kart-kopyala:hover {{ background:var(--gold); color:#fff; border-color:var(--gold); }}
  .kart-detay summary {{
    cursor: pointer; font-size: 12.5px; color: var(--navy); font-weight: 600;
    padding-top: 8px; border-top: 1px dashed var(--border);
    list-style: none;
  }}
  .kart-detay summary::-webkit-details-marker {{ display: none; }}
  .kart-detay summary:hover {{ color: var(--gold); }}
  .kart-detay[open] summary {{ margin-bottom: 8px; }}
  .detay-satir {{
    font-size: 12.5px; color: var(--ink); line-height: 1.7;
    background: var(--cream-2); border-radius: 8px; padding: 4px 12px;
  }}
  .detay-satir:first-child {{ border-radius: 8px 8px 0 0; padding-top: 10px; }}
  .detay-satir:last-child {{ border-radius: 0 0 8px 8px; padding-bottom: 10px; }}
  .detay-etiket {{ color: var(--ink-soft); font-weight: 600; }}
  .detay-grup {{ margin-bottom: 6px; }}
  .detay-grup:last-child {{ margin-bottom: 0; }}
  @media (max-width: 640px) {{
    header, main, nav.harfler {{ padding-left: 16px; padding-right: 16px; }}
    header {{ padding-top: 14px; padding-bottom: 10px; }}
    header h1 {{ font-size: 19px; line-height: 1.25; }}
    header .meta {{ font-size: 11.5px; }}
    header .meta.meta-tek {{ font-size: 10px; }}
    nav.harfler {{
      flex-wrap: nowrap;
      overflow-x: auto;
      -webkit-overflow-scrolling: touch;
      scrollbar-width: none;
    }}
    nav.harfler::-webkit-scrollbar {{ display: none; }}
    nav.harfler .harf {{ flex-shrink: 0; }}
  }}
</style>
</head>
<body>
<header>
  {"" if not baslik_goster else f'<h1>{_esc(pano_basligi)}</h1>'}
  <div class="meta{'' if baslik_goster else ' meta-tek'}">Oluşturulma: {tarih_str} &middot; Toplam kayıt: {toplam} &middot; {len(sirali_ilceler)} ilçe</div>
</header>
<nav class="harfler">{nav_html}</nav>
<main>
{bolumler_html}
</main>
<script>
function telGecerli(ham) {{
  var r = (ham || '').replace(/\\D/g, '');
  if (r.length === 12 && r.indexOf('90') === 0) r = r.slice(2);
  else if (r.length === 11 && r.charAt(0) === '0') r = r.slice(1);
  return (r.length === 10 && r.charAt(0) === '5') ? r : null;
}}
function telGirdi(inp, yapistirma) {{
  clearTimeout(inp._t);
  var d = inp.parentNode.querySelector('.kart-tel-durum');
  d.className = 'kart-tel-durum';
  if (!inp.value.trim()) {{ d.textContent = ''; return; }}
  inp._t = setTimeout(function() {{
    if (!telGecerli(inp.value)) {{
      d.className = 'kart-tel-durum hata';
      d.textContent = 'Numara 10 haneli cep numarası olmalı (5xx xxx xx xx)';
      return;
    }}
    d.textContent = 'Kaydediliyor…';
    var kart = inp.closest('.kart');
    window.parent.postMessage({{ fsboTel: true, link: kart.getAttribute('data-link'),
      tel: inp.value, n: Date.now() + '-' + Math.random() }}, '*');
  }}, yapistirma ? 250 : 900);
}}
window.addEventListener('message', function(e) {{
  var m = e.data || {{}};
  if (m.fsboDurum !== true) return;
  var kartlar = document.querySelectorAll('.kart[data-link]');
  var kayitli = m.kayitli || {{}};
  var sonuc = m.sonuc || null;
  kartlar.forEach(function(k) {{
    var inp = k.querySelector('.kart-tel-input');
    if (!inp) return;
    var d = k.querySelector('.kart-tel-durum');
    var link = k.getAttribute('data-link');
    if (kayitli[link]) {{
      inp.value = kayitli[link]; inp.readOnly = true;
      d.className = 'kart-tel-durum ok'; d.textContent = '✓ Rehberim\\'de kayıtlı (FSBO)';
    }}
    if (sonuc && sonuc.link === link) {{
      if (sonuc.ok) {{ inp.readOnly = true; d.className = 'kart-tel-durum ok'; d.textContent = sonuc.mesaj; }}
      else {{ d.className = 'kart-tel-durum hata'; d.textContent = sonuc.mesaj; }}
    }}
  }});
}});
function ilanNoKopyala(btn, metin) {{
  function bitti() {{
    var eski = btn.getAttribute('data-eski') || btn.textContent;
    btn.setAttribute('data-eski', eski);
    btn.textContent = 'Kopyalandı ✓';
    setTimeout(function() {{ btn.textContent = eski; }}, 1500);
  }}
  function yedek() {{
    var t = document.createElement('textarea');
    t.value = metin; t.setAttribute('readonly', '');
    t.style.position = 'fixed'; t.style.opacity = '0';
    document.body.appendChild(t); t.select();
    try {{ document.execCommand('copy'); }} catch (e) {{}}
    document.body.removeChild(t); bitti();
  }}
  if (navigator.clipboard && navigator.clipboard.writeText) {{
    navigator.clipboard.writeText(metin).then(bitti, yedek);
  }} else {{ yedek(); }}
}}
function panoyaKaydir(harf) {{
  var hedef = document.querySelector('[data-harf-ilk="' + harf + '"]');
  if (!hedef) return;
  var nav = document.querySelector('nav.harfler');
  var navYuksekligi = nav ? nav.offsetHeight : 0;
  var hedefKonum = hedef.getBoundingClientRect().top + window.pageYOffset - navYuksekligi - 12;
  window.scrollTo({{ top: hedefKonum, behavior: 'smooth' }});
}}
</script>
</body>
</html>"""

    buffer = BytesIO(html.encode("utf-8"))
    buffer.seek(0)
    return buffer


PANO_BUCKET = "pano-paylasim"


def pano_yukle_ve_link_al(html_bytes, dosya_on_eki="pano", app_base_url=None):
    """
    Üretilen HTML panoyu Supabase Storage'daki public bucket'a yükler ve
    kalıcı, tahmin edilmesi güç (rastgele token'lı) bir public URL döner.

    Bucket'ın "public=true" olması, link'i bilen herkesin dosyayı
    açabilmesini sağlar — ekstra bir giriş/şifre gerekmez. Yükleme işlemi
    ise sadece bu backend (service key ile) yapabilir, dışarıdan biri
    bucket'a dosya ekleyemez.

    NOT: supabase-py'nin storage.upload() metodundaki file_options
    (Content-Type) parametresi kütüphane sürümüne göre farklı anahtar
    isimleri bekleyebiliyor ve sessizce yok sayılabiliyor — bu da
    tarayıcının HTML'i render etmek yerine ham kaynak kod olarak
    göstermesine yol açar. Bunu kesin garanti altına almak için burada
    kütüphane yerine doğrudan Supabase Storage REST API'sine HTTP
    isteği atılıyor, Content-Type başlığı elle set ediliyor.
    """
    import requests

    supabase_url = st.secrets["supabase"]["url"].rstrip("/")
    service_key = st.secrets["supabase"]["secret_key"]

    token = uuid.uuid4().hex[:16]
    tarih_klasoru = datetime.now().strftime("%Y%m")
    dosya_yolu = f"{tarih_klasoru}/{dosya_on_eki}_{token}.html"

    yukleme_url = f"{supabase_url}/storage/v1/object/{PANO_BUCKET}/{dosya_yolu}"
    yanit = requests.post(
        yukleme_url,
        headers={
            "Authorization": f"Bearer {service_key}",
            "apikey": service_key,
            "Content-Type": "text/html; charset=utf-8",
            "x-upsert": "true",
        },
        data=html_bytes,
        timeout=30,
    )
    yanit.raise_for_status()

    # ÖNEMLİ: Supabase Storage, public bucket'lardaki HTML dosyalarını
    # güvenlik amaçlı "text/plain" olarak sunuyor (Content-Type'ı biz ne
    # gönderirsek gönderelim) — tarayıcı doğrudan bu linke giderse sayfa
    # render olmaz, ham kaynak kod görünür. Bu yüzden kullanıcıya Storage
    # linkini değil, Karma App içindeki Pano_Goruntule sayfasının linkini
    # veriyoruz — o sayfa dosyayı backend'de çekip kendi içinde render
    # ediyor, Supabase'in kısıtlamasını by-pass ediyor.
    # app_base_url dışarıdan verilirse (ör. GitHub Actions'taki bildirim
    # işi — orada st.secrets["app"] yok) o kullanılır; verilmezse eski
    # davranış: st.secrets["app"]["base_url"].
    if app_base_url:
        app_base_url = app_base_url.rstrip("/")
    else:
        try:
            app_base_url = st.secrets["app"]["base_url"].rstrip("/")
        except Exception:
            app_base_url = None

    if not app_base_url:
        st.warning(
            "⚠️ secrets.toml'da [app] bölümüne `base_url` eklenmemiş — "
            "paylaşım linki yerel adresle (localhost) üretilecek, bu link "
            "sadece bu bilgisayardan açılır, telefondan AÇILMAZ. Canlı "
            "linkin çalışması için secrets.toml'a şunu ekle:\n\n"
            '[app]\nbase_url = "https://startkey-zeta.streamlit.app"'
        )
        app_base_url = "http://localhost:8501"

    goruntuleme_url = f"{app_base_url}/Pano_Goruntule?p={dosya_yolu}"
    return goruntuleme_url


_PAYLASIM_TEST_ISIMLERI = {"meltem bulu"}


def pazar_pano_paylasim_blogu(ilanlar, pano_basligi, mesaj_ozeti, key_prefix, dosya_on_eki="pazar"):
    """FSBO İlanları / Startkey İlanları ekranlarında, EKRANDA O AN
    GÖRÜNEN (filtrelenmiş) ilan listesinin bir "anlık görüntüsünü" tek
    tıkla paylaşılabilir bir linke çeviren blok. YENİ (05.10.2026 —
    Meltem: "WhatsApp'tan 'bölgenizde bugün 3 yeni FSBO ilanı eklendi'
    mesajının altına, sadece o 3 ilanı gösteren bir link koymak").

    Talep/Portföy panolarındaki pano_export_butonu_goster ile AYNI altyapı
    (pano_yukle_ve_link_al -> Supabase Storage + Pano_Goruntule sayfası,
    linki bilen herkes oturum açmadan görür) — tek fark içerik:
    pazar_ilan_pano_html_olustur ile izmir_pazar_ilanlar satırlarından
    üretilen pano. Link o anki liste için DONDURULMUŞ bir kopyadır (sonra
    yeni ilan çıksa o linke eklenmez); yeni ilan olunca yeniden link
    üretilir. Filtre değişirse (ilan kümesi farklılaşırsa) eski link
    ekranda gösterilmez, yeniden oluşturmak gerekir.

    TEST AŞAMASINDA yalnızca Meltem Bulu (admin) görür — bkz. aşağıdaki
    _PAYLASIM_TEST_ISIMLERI kontrolü.

    mesaj_ozeti: linkin üstüne yazılacak cümle, örn. "Bölgenizde bugün 3
    yeni FSBO ilanı eklendi." — çağıran taraf filtreye göre kurar."""
    # TEST AŞAMASI (05.10.2026 — Meltem: "şimdilik sadece bende çalışacak,
    # test amaçlı"): şimdilik YALNIZCA "Meltem Bulu" adlı hesap görür.
    # (İlk sürümde ayrıca rol == "admin" şartı vardı; Meltem'in danışman
    # paneli oturumunda rol farklı geldiği için blok hiç görünmedi, bu
    # yüzden şart kaldırıldı — yalnızca ad kontrolü yapılıyor.) Daha geniş
    # açmak için _PAYLASIM_TEST_ISIMLERI boşaltılıp rol kontrolü eklenir.
    kullanici = st.session_state.get("kullanici", {}) or {}
    ad = str(
        st.session_state.get("user_name")
        or kullanici.get("ad_soyad")
        or kullanici.get("ad")
        or ""
    ).strip().lower()
    if ad not in _PAYLASIM_TEST_ISIMLERI:
        return
    if not ilanlar:
        return

    # Ekrandaki ilan kümesinin parmak izi — filtre değişince eski link
    # yanlışlıkla yeni listeyle eşleşmiş gibi gösterilmesin.
    parmak_izi = "|".join(sorted(str(v.get("id")) for v in ilanlar))
    url_key = f"{key_prefix}_paylasim_url"
    fp_key = f"{key_prefix}_paylasim_fp"

    with st.expander(f"🔗 Bu listeyi paylaş ({len(ilanlar)} ilan) — WhatsApp için link"):
        st.caption(
            "Ekranda şu an görünen ilanların bir kopyasını linke çevirir; link "
            "oturum açmadan, telefondan da açılır ve sadece bu ilanları gösterir."
        )
        if st.button("🔗 Paylaşım Linki Oluştur", key=f"{key_prefix}_paylasim_btn"):
            with st.spinner("Link oluşturuluyor..."):
                try:
                    html_buf = pazar_ilan_pano_html_olustur(ilanlar, pano_basligi, baslik_goster=False)
                    url = pano_yukle_ve_link_al(html_buf.getvalue(), dosya_on_eki)
                    st.session_state[url_key] = url
                    st.session_state[fp_key] = parmak_izi
                except Exception as e:
                    st.error(f"Link oluşturulamadı: {e}")

        url = st.session_state.get(url_key)
        if url and st.session_state.get(fp_key) == parmak_izi:
            st.success("Link hazır — aşağıdaki metni WhatsApp'a yapıştırabilirsin:")
            st.code(f"{mesaj_ozeti}\n{url}", language=None)
            st.caption(
                "⚠️ Bu link'i bilen herkes (şifre/giriş gerekmeden) bu ilanları görebilir. "
                "Link sabit bir kopyadır — sonradan çıkan yeni ilanlar ona eklenmez."
            )


def pano_export_butonu_goster(kayitlar, pano_basligi, kayit_tipi="talep", dosya_on_eki="pano", key_prefix="pano"):
    """Sayfaya '🗂️ İlan Panosu' üretme, indirme ve paylaşım linki alma
    seçeneklerini ekler."""
    toplam = len(kayitlar)
    uret = st.button(
        f"🗂️ İlan Panosu Oluştur ({toplam} kayıt)",
        key=f"{key_prefix}_pano_btn",
        use_container_width=False,
    )
    if uret:
        if toplam == 0:
            st.warning("Panoya eklenecek kayıt yok — filtreyi genişletmeyi deneyin.")
        else:
            with st.spinner("İlan panosu hazırlanıyor..."):
                dosya = pano_html_olustur(kayitlar, pano_basligi, kayit_tipi)
            html_bytes = dosya.getvalue()
            st.session_state[f"{key_prefix}_pano_hazir"] = html_bytes

    hazir_dosya = st.session_state.get(f"{key_prefix}_pano_hazir")
    if hazir_dosya:
        dosya_adi = f"{dosya_on_eki}_{datetime.now().strftime('%Y%m%d_%H%M')}.html"
        col1, col2 = st.columns(2)
        with col1:
            st.download_button(
                label="⬇️ Bilgisayara indir",
                data=hazir_dosya,
                file_name=dosya_adi,
                mime="text/html",
                key=f"{key_prefix}_pano_download",
                use_container_width=True,
            )
        with col2:
            link_uret = st.button(
                "🔗 Paylaşım Linki Oluştur",
                key=f"{key_prefix}_pano_link_btn",
                use_container_width=True,
            )
        if link_uret:
            with st.spinner("Link oluşturuluyor..."):
                try:
                    url = pano_yukle_ve_link_al(hazir_dosya, dosya_on_eki)
                    st.session_state[f"{key_prefix}_pano_url"] = url
                except Exception as e:
                    st.error(f"Link oluşturulamadı: {e}")

        url = st.session_state.get(f"{key_prefix}_pano_url")
        if url:
            st.success("Link hazır — ofis ekibiyle paylaşabilirsin (telefon dahil, her cihazda açılır):")
            st.code(url, language=None)
            st.caption(
                "⚠️ Bu link'i bilen herkes (şifre/giriş gerekmeden) panoyu görebilir — "
                "sadece güvendiğin kişilerle paylaş."
            )
