# core/bolge_pano.py
# -*- coding: utf-8 -*-
"""
"Bölge Odaları" görünümü — Talep / Portföy Panosu için (05.11.2026).

pano_export.pano_html_olustur(gorunum="bolgeler") bu modülü kullanır.
Alfabetik (A-Z) görünüm AYNEN durur; bu modül sadece onun yerine geçen
alternatif bir <nav>+<main> gövdesi, ek CSS ve ek JS üretir.

Bu modül kart HTML'i ÜRETMEZ — hazır kart HTML'lerini alır
(pano_export._kart_html'in çıktısı) ve ilçe/bölge kutularına dağıtır;
böylece kart görünümü, ⭐ favori, ×N gönderim rozeti vb. tek yerde kalır.

Girdi (gruplar): {ilce_adi: [ {"islem": "Satılık|Kiralık|Belirsiz",
                               "yeni": bool, "html": "<div class=kart>…"} ]}
Filtreler (işlem/zaman/mülk/ilçe) bu noktaya gelmeden Streamlit tarafında
uygulanmıştır; buradaki sayılar o yüzden her zaman filtreli sayılardır.
"""
from html import escape as _esc

from core.bolgeler import BOLGELER, bolge_anahtari

KART_LIMIT = 6   # bir ilçe açılınca ilk kaç kart görünsün (gerisi "daha fazla")


def _sayim(liste):
    s = sum(1 for k in liste if k["islem"] == "Satılık")
    k_ = sum(1 for k in liste if k["islem"] == "Kiralık")
    b = len(liste) - s - k_
    return s, k_, b


def _sayim_html(liste, birim):
    s, k, b = _sayim(liste)
    parca = []
    if s:
        parca.append(f"{s} satılık")
    if k:
        parca.append(f"{k} kiralık")
    if b:
        parca.append(f"{b} belirsiz")
    ek = f' <span class="bp-ayrinti">({" / ".join(parca)})</span>' if parca else ""
    return f"<b>{len(liste)} {birim}</b>{ek}"


def _ilce_etiketi(ilce):
    return "Diğer / belirtilmemiş" if ilce == "Diğer" else ilce


def govde_olustur(gruplar, kayit_tipi, onceliklu_ilceler=None):
    """-> (nav_html, main_html)"""
    birim = "talep" if kayit_tipi == "talep" else "portföy"
    oncelikli = {i for i in (onceliklu_ilceler or [])}

    # ilçe -> bölge
    bolge_ilceleri = {b[0]: {} for b in BOLGELER}
    for ilce, liste in gruplar.items():
        bolge_ilceleri[bolge_anahtari(ilce)][ilce] = liste

    nav_parca, kutular = [], []
    sayac = 0
    for anahtar, ad, renk, tum in BOLGELER:
        dolu = bolge_ilceleri[anahtar]
        tum_kayit = [k for liste in dolu.values() for k in liste]
        yeni_toplam = sum(1 for k in tum_kayit if k["yeni"])

        # sıralama: öncelikli ilçeler önce, sonra kayıt sayısı (çoktan aza), sonra ad
        sirali = sorted(
            dolu.items(),
            key=lambda kv: (kv[0] not in oncelikli, -len(kv[1]), kv[0]),
        )
        satirlar = []
        for ilce, liste in sirali:
            sayac += 1
            yeni = sum(1 for k in liste if k["yeni"])
            yeni_rozet = f'<span class="bp-yeni">{yeni} yeni</span>' if yeni else ""
            yildiz = '<span class="bp-yildiz" title="Uzmanlık bölgen">★</span>' if ilce in oncelikli else ""
            kartlar = []
            for i, k in enumerate(liste):
                kartlar.append(k["html"] if i < KART_LIMIT else k["html"].replace('<div class="kart"', '<div class="kart bp-gizli"', 1))
            daha = ""
            if len(liste) > KART_LIMIT:
                daha = (f'<button type="button" class="bp-daha" data-bp-daha="1">'
                        f'{len(liste) - KART_LIMIT} {birim} daha göster</button>')
            satirlar.append(f"""
            <div class="bp-ilce" id="bp-i{sayac}">
              <button type="button" class="bp-satir" data-bp-ilce="bp-i{sayac}" aria-expanded="false">
                <span class="bp-nokta"></span>
                <span class="bp-ad">{_esc(_ilce_etiketi(ilce))}{yildiz}</span>
                <span class="bp-say">{_sayim_html(liste, birim)}</span>
                {yeni_rozet}
                <span class="bp-ok">▾</span>
              </button>
              <div class="bp-panel"><div class="kart-grid">{''.join(kartlar)}</div>{daha}</div>
            </div>""")

        bos_not = ""
        if anahtar != "disi":
            bos = [i for i in tum if i not in dolu]
            if bos:
                bos_not = f'<div class="bp-bos">Kaydı olmayan {len(bos)} ilçe: {_esc(", ".join(bos))}</div>'
        if not satirlar and anahtar == "disi":
            bos_not = '<div class="bp-bos">Bu filtrede kayıt yok.</div>'

        ozet_sol = f"{len(dolu)} ilçede kayıt var" if dolu else "kayıt yok"
        ust_yeni = f' · <span class="bp-yeni">{yeni_toplam} yeni</span>' if yeni_toplam else ""
        kutular.append(f"""
        <section class="bp-bolge" id="bp-b-{anahtar}" style="--renk:{renk}" data-n="{len(tum_kayit)}">
          <button type="button" class="bp-baslik" data-bp-bolge="bp-b-{anahtar}">
            <span class="bp-bolge-ad">{_esc(ad)}<span class="bp-bolge-ok">▾</span></span>
            <span class="bp-bolge-say">{_sayim_html(tum_kayit, birim)}</span>
            <span class="bp-bolge-alt">{ozet_sol}{ust_yeni}</span>
          </button>
          <div class="bp-icerik">{''.join(satirlar)}{bos_not}</div>
        </section>""")

        kisa = ad.split(" /")[0]
        if anahtar != "disi":
            kisa = kisa.replace("İzmir ", "")
        yeni_chip = f'<span class="bp-yeni">{yeni_toplam}</span>' if yeni_toplam else ""
        nav_parca.append(
            f'<a href="javascript:void(0)" class="bp-chip" data-bp-git="bp-b-{anahtar}">'
            f'{_esc(kisa)} · {len(tum_kayit)}{yeni_chip}</a>'
        )

    nav = f'<nav class="bp-nav">{"".join(nav_parca)}</nav>'
    main = f'<div class="bp-izgara">{"".join(kutular)}</div>'
    return nav, main


CSS = """
  .bp-nav{display:none;position:sticky;top:0;z-index:10;gap:6px;overflow-x:auto;
    padding:8px 16px;background:rgba(243,244,246,0.95);backdrop-filter:blur(6px);
    border-bottom:1px solid var(--border);scrollbar-width:none}
  .bp-nav::-webkit-scrollbar{display:none}
  .bp-chip{flex:none;border:1px solid var(--border-strong);background:var(--card);color:var(--navy);
    border-radius:999px;padding:6px 12px;font-size:12.5px;font-weight:700;white-space:nowrap;
    text-decoration:none;cursor:pointer}
  .bp-chip .bp-yeni{margin-left:5px;padding:1px 6px}
  .bp-izgara{display:grid;grid-template-columns:1fr 1fr;gap:16px;align-items:start}
  .bp-bolge{background:var(--card);border:1px solid var(--border);border-top:5px solid var(--renk);
    border-radius:14px;box-shadow:var(--shadow);overflow:hidden;scroll-margin-top:60px}
  .bp-baslik{display:block;width:100%;text-align:left;background:none;border:0;padding:14px 16px 10px;
    font:inherit;color:inherit;cursor:default}
  .bp-bolge-ad{font-family:'Montserrat',sans-serif;font-weight:800;font-size:17px;color:var(--navy)}
  .bp-bolge-ok{display:none;margin-left:8px;color:var(--ink-soft);font-size:13px}
  .bp-bolge-say{float:right;font-size:13px;color:var(--navy);margin-top:3px}
  .bp-bolge-alt{display:block;clear:both;font-size:12px;color:var(--ink-soft);margin-top:4px}
  .bp-ayrinti{color:var(--ink-soft);font-weight:400}
  .bp-yeni{display:inline-block;background:var(--renk,#bb5f3c);color:#fff;border-radius:999px;
    font-size:11px;font-weight:700;padding:2px 8px}
  .bp-bolge .bp-bolge-alt .bp-yeni{background:#bb5f3c}
  .bp-ilce{border-top:1px solid var(--border)}
  .bp-satir{display:flex;align-items:center;flex-wrap:wrap;gap:4px 10px;width:100%;text-align:left;
    background:none;border:0;padding:11px 16px;font:inherit;color:var(--ink);cursor:pointer}
  .bp-satir:hover{background:var(--cream-2)}
  .bp-nokta{width:9px;height:9px;border-radius:50%;background:var(--renk);flex:none}
  .bp-ad{font-weight:700;color:var(--navy);min-width:96px}
  .bp-yildiz{color:var(--gold);margin-left:4px}
  .bp-say{font-size:13px;color:var(--navy)}
  .bp-ok{margin-left:auto;color:var(--ink-soft);transition:transform .15s}
  .bp-ilce.ac .bp-ok{transform:rotate(180deg)}
  .bp-panel{display:none;padding:4px 14px 14px;background:var(--cream-2)}
  .bp-ilce.ac .bp-panel{display:block}
  .bp-panel .kart-grid{grid-template-columns:repeat(auto-fill,minmax(250px,1fr));padding-top:10px}
  .bp-gizli{display:none}
  .bp-panel.hepsi .bp-gizli{display:block}
  .bp-daha{margin-top:12px;border:1px solid var(--border-strong);background:var(--card);color:var(--navy);
    border-radius:999px;padding:7px 14px;font:inherit;font-size:13px;font-weight:600;cursor:pointer}
  .bp-bos{padding:10px 16px 12px;font-size:12px;color:var(--ink-soft);border-top:1px solid var(--border)}
  @media (max-width:760px){
    .bp-nav{display:flex}
    .bp-izgara{grid-template-columns:1fr}
    .bp-baslik{cursor:pointer}
    .bp-bolge-ok{display:inline}
    .bp-bolge.kapali .bp-icerik{display:none}
    .bp-bolge.kapali .bp-bolge-ok{transform:rotate(-90deg);display:inline-block}
    .bp-bolge-ad{font-size:16px}
    .bp-bolge-say{float:none;display:block;margin-top:5px}
    .bp-panel .kart-grid{grid-template-columns:1fr}
    .bp-ad{min-width:0}
  }
"""

JS = """
(function(){
  var dar = function(){ return window.matchMedia('(max-width:760px)').matches; };
  // Telefonda: kayıt içeren ilk iki bölge açık, gerisi kapalı başlar.
  function baslangic(){
    if(!dar()) return;
    var acilan = 0;
    document.querySelectorAll('.bp-bolge').forEach(function(b){
      var dolu = parseInt(b.getAttribute('data-n')||'0',10) > 0;
      if(dolu && acilan < 2){ acilan++; } else { b.classList.add('kapali'); }
    });
  }
  document.addEventListener('click', function(e){
    var t = e.target.closest('[data-bp-ilce],[data-bp-bolge],[data-bp-daha],[data-bp-git]');
    if(!t) return;
    if(t.hasAttribute('data-bp-ilce')){
      var el = document.getElementById(t.getAttribute('data-bp-ilce'));
      var ac = el.classList.toggle('ac');
      t.setAttribute('aria-expanded', ac ? 'true' : 'false');
    } else if(t.hasAttribute('data-bp-bolge')){
      if(!dar()) return;
      document.getElementById(t.getAttribute('data-bp-bolge')).classList.toggle('kapali');
    } else if(t.hasAttribute('data-bp-daha')){
      t.parentNode.classList.add('hepsi'); t.style.display='none';
    } else if(t.hasAttribute('data-bp-git')){
      var b = document.getElementById(t.getAttribute('data-bp-git'));
      b.classList.remove('kapali');
      var nav = document.querySelector('.bp-nav');
      var y = b.getBoundingClientRect().top + window.pageYOffset - (nav ? nav.offsetHeight : 0) - 8;
      window.scrollTo({top:y, behavior:'smooth'});
    }
  });
  baslangic();
})();
"""
