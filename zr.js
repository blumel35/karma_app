/* Zeta Radar · ortak çekirdek (giriş, üst bar, favoriler, talep kartı) */
(function () {
  'use strict';

  var SUPABASE_URL = 'https://lfpnkuldlirnljsrkkyf.supabase.co';
  var SUPABASE_KEY = 'sb_publishable_LwnIYzskXmuq6BLNYI5ngw_JUk0TMgj'; // herkese açık anahtar; veriler RPC + giriş kontrolüyle korunur

  var KOK = new URL('.', document.currentScript.src).href; // sitenin kök adresi (alt klasörde de çalışır)

  var IZMIR_ILCELERI = ['Aliağa', 'Balçova', 'Bayındır', 'Bayraklı', 'Bergama', 'Beydağ', 'Bornova', 'Buca',
    'Çeşme', 'Çiğli', 'Dikili', 'Foça', 'Gaziemir', 'Güzelbahçe', 'Karabağlar', 'Karaburun', 'Karşıyaka',
    'Kemalpaşa', 'Kınık', 'Kiraz', 'Konak', 'Menderes', 'Menemen', 'Narlıdere', 'Ödemiş', 'Seferihisar',
    'Selçuk', 'Tire', 'Torbalı', 'Urla'];

  var SAYFALAR = [
    { k: 'ana', ad: 'Ana sayfa', yol: '', hazir: true },
    { k: 'talepler', ad: 'Talepler', yol: 'talepler/', hazir: true },
    { k: 'portfoyler', ad: 'Portföyler', yol: 'portfoyler/', hazir: true },
    { k: 'fsbo', ad: 'FSBO', yol: 'fsbo/', hazir: true },
    { k: 'startkey', ad: 'Startkey', yol: 'startkey/', hazir: true },
    { k: 'senaryo', ad: 'Senaryo', yol: 'senaryo/', hazir: true }
  ];

  var PALET = ['#C23B32', '#1C2B47', '#B98A2C', '#5F8266', '#7A5C8E', '#3E7C8A', '#A4522E', '#5A6B4E', '#8A4A66'];

  var sb = window.supabase.createClient(SUPABASE_URL, SUPABASE_KEY, {
    auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true }
  });

  /* ── küçük yardımcılar ─────────────────────────────── */
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function trKucuk(s) { return String(s || '').replace(/I/g, 'ı').replace(/İ/g, 'i').toLocaleLowerCase('tr'); }
  function norm(s) { return trKucuk(s).replace(/[^0-9a-zçğıöşü]+/g, ' ').trim(); }
  function ilceNorm(s) {
    s = String(s || '').trim();
    if (!s) return '';
    var k = trKucuk(s);
    return k.charAt(0).toLocaleUpperCase('tr') + k.slice(1);
  }
  function ilceleri(v) {
    var l = Array.isArray(v.ilceler) ? v.ilceler.filter(Boolean) : [];
    if (!l.length && v.ilce) l = [v.ilce];
    return l.map(ilceNorm).filter(function (x) { return x && x !== 'Diğer bölge'; });
  }
  function anaIlce(v) { var l = ilceleri(v); return l[0] || 'Diğer'; }
  function ilceRenk(ad) {
    var h = 0, s = String(ad || '');
    for (var i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
    return PALET[h % PALET.length];
  }
  function isimAyikla(g) {
    g = String(g || '');
    return (g.indexOf('<') >= 0 ? g.split('<')[0] : g).trim().replace(/^"|"$/g, '');
  }
  function islemNorm(v) {
    var l = trKucuk(v.islem_tipi);
    if (l.indexOf('kiral') >= 0) return 'Kiralık';
    if (l.indexOf('satıl') >= 0 || l.indexOf('satil') >= 0) return 'Satılık';
    return 'Belirsiz';
  }
  function kaynakEtiket(v) {
    return ['zeta', 'zeta1', 'zeta2', 'ofis'].indexOf(String(v.kaynak || '').trim().toLowerCase()) >= 0 ? 'Zeta' : 'Startkey';
  }
  function butceSayi(d) {
    var s = String(d == null ? '' : d).trim();
    return /^\d+(\.\d+)?$/.test(s) ? parseFloat(s) : null;
  }
  function butceYaz(d) {
    var n = butceSayi(d);
    if (n !== null) return Math.round(n).toLocaleString('tr-TR') + ' TL';
    return String(d || '').trim() || '-';
  }
  function zamanYaz(iso) {
    if (!iso) return '';
    var d = new Date(iso); if (isNaN(d)) return '';
    var simdi = new Date();
    var saat = d.toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' });
    var gun = function (x) { return new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime(); };
    var fark = Math.round((gun(simdi) - gun(d)) / 86400000);
    if (fark === 0) return 'bugün ' + saat;
    if (fark === 1) return 'dün ' + saat;
    var o = { day: '2-digit', month: '2-digit' };
    if (d.getFullYear() !== simdi.getFullYear()) o.year = 'numeric';
    return d.toLocaleDateString('tr-TR', o) + ' ' + saat;
  }
  function htmlMetin(h) {
    if (!h) return '';
    var s = String(h).replace(/<br\s*\/?>/gi, '\n').replace(/<\/(p|div|tr|li)>/gi, '\n');
    var d = new DOMParser().parseFromString(s, 'text/html');
    return (d.body.textContent || '').replace(/\n{3,}/g, '\n\n').trim();
  }
  function bildir(m) {
    var b = document.createElement('div'); b.className = 'bildirim'; b.textContent = m;
    document.body.appendChild(b); setTimeout(function () { b.remove(); }, 2600);
  }
  function epostaAyikla(g) { var m = String(g || '').match(/[\w.+-]+@[\w-]+\.[\w.]+/); return m ? m[0] : ''; }
  function iletisimHtml(v) {
    var not = String(v.iletisim_not || '').trim(), ep = epostaAyikla(v.talep_eden_danisan), parca = [];
    var tel = not.match(/(\+?90[\s.-]?)?0?\(?5\d{2}\)?[\s.-]?\d{3}[\s.-]?\d{2}[\s.-]?\d{2}/g) || [];
    tel.forEach(function (t) {
      var d = t.replace(/\D/g, '').replace(/^90/, '').replace(/^0/, '');
      parca.push('<a href="tel:+90' + d + '">' + esc(t.trim()) + '</a>');
    });
    var kalan = not; tel.forEach(function (t) { kalan = kalan.replace(t, ''); });
    kalan = kalan.replace(/[\s,;:/-]+$/, '').replace(/^[\s,;:/-]+/, '').trim();
    if (ep && kalan.indexOf(ep) >= 0) kalan = kalan.replace(ep, '').trim();
    if (kalan) parca.push('<span>' + esc(kalan) + '</span>');
    if (ep) parca.push('<a href="mailto:' + esc(ep) + '">' + esc(ep) + '</a>');
    return parca.join(' · ');
  }
  function bas(ad) {
    var p = String(ad || '').trim().split(/\s+/);
    return ((p[0] || '').charAt(0) + (p.length > 1 ? p[p.length - 1].charAt(0) : '')).toLocaleUpperCase('tr') || '?';
  }

  var LOGO = '<svg width="36" height="36" viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="20" fill="#0F2340"/><path d="M20 20 L32 9" stroke="#D4A437" stroke-width="2" stroke-linecap="round"/><circle cx="32" cy="9" r="2.6" fill="#F2C94C"/><text x="20" y="26" text-anchor="middle" font-family="Space Grotesk,Inter,sans-serif" font-weight="700" font-size="15" fill="#FFFFFF">ZR</text></svg>';
  var YILDIZ = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l2.8 5.8 6.2.9-4.5 4.4 1 6.2L12 17.4 6.5 20.3l1-6.2L3 9.7l6.2-.9z"/></svg>';

  /* ── giriş ─────────────────────────────────────────── */
  function girisEkrani(mesaj) {
    document.body.innerHTML =
      '<div class="giris-zemin"><form class="giris" id="girisForm">' +
      '<div class="marka">' + LOGO + '<b>Zeta Radar</b></div>' +
      '<div style="font-size:14px;color:var(--yazi2)">Startkey Zeta danışman girişi</div>' +
      (mesaj ? '<div class="mesaj hata-m">' + esc(mesaj) + '</div>' : '') +
      '<div id="girisMesaj"></div>' +
      '<label>E-posta<input type="email" id="gEmail" autocomplete="username" required></label>' +
      '<label>Şifre<input type="password" id="gSifre" autocomplete="current-password" required></label>' +
      '<button class="btn ana" type="submit" id="gBtn">Giriş yap</button>' +
      '<button class="link-btn" type="button" id="gUnuttum">Şifremi unuttum</button>' +
      '</form></div>';
    var m = document.getElementById('girisMesaj');
    document.getElementById('girisForm').onsubmit = function (e) {
      e.preventDefault();
      var btn = document.getElementById('gBtn'); btn.disabled = true; btn.textContent = 'Giriş yapılıyor…';
      sb.auth.signInWithPassword({
        email: document.getElementById('gEmail').value.trim(),
        password: document.getElementById('gSifre').value
      }).then(function (r) {
        if (r.error) {
          btn.disabled = false; btn.textContent = 'Giriş yap';
          m.innerHTML = '<div class="mesaj hata-m">E-posta veya şifre hatalı.</div>';
        } else location.reload();
      });
    };
    document.getElementById('gUnuttum').onclick = function () {
      var em = document.getElementById('gEmail').value.trim();
      if (!em) { m.innerHTML = '<div class="mesaj hata-m">Önce e-posta adresini yaz.</div>'; return; }
      sb.auth.resetPasswordForEmail(em, { redirectTo: KOK + 'sifre/' }).then(function (r) {
        m.innerHTML = r.error
          ? '<div class="mesaj hata-m">E-posta gönderilemedi. Adresini kontrol edip birkaç dakika sonra tekrar dene.</div>'
          : '<div class="mesaj ok">Şifre yenileme bağlantısı e-postana gönderildi.</div>';
      });
    };
  }

  /* ── üst bar ───────────────────────────────────────── */
  function ustBar(aktif, ben) {
    var nav = SAYFALAR.map(function (s) {
      if (!s.hazir) return '<span title="Yakında">' + s.ad + '</span>';
      return '<a href="' + KOK + s.yol + '"' + (s.k === aktif ? ' class="aktif" aria-current="page"' : '') + '>' + s.ad + '</a>';
    }).join('');
    var h = document.createElement('header');
    h.className = 'zr-ust';
    h.innerHTML = '<div class="zr-ust-ic">' +
      '<a class="zr-logo" href="' + KOK + '">' + LOGO + '<b>Zeta Radar</b></a>' +
      '<nav class="zr-nav" aria-label="Sayfalar">' + nav + '</nav>' +
      '<div class="zr-sag">' +
      '<a class="zr-fav" href="' + KOK + 'takip/" aria-label="FSBO takip listem" title="FSBO takip listem"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#9FD8C2" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3h12v18l-6-4-6 4z"/></svg><span id="takipSay">·</span></a>' +
      '<a class="zr-fav" href="' + KOK + 'favoriler/" aria-label="Favoriler" title="Favorilerim"><svg width="18" height="18" viewBox="0 0 24 24" fill="#F2C94C" stroke="#F2C94C" stroke-width="1.6" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l2.8 5.8 6.2.9-4.5 4.4 1 6.2L12 17.4 6.5 20.3l1-6.2L3 9.7l6.2-.9z"/></svg><span id="favSay">·</span></a>' +
      '<button class="zr-kisi" id="kisiBtn" aria-haspopup="true" aria-expanded="false"><span class="zr-avatar">' + esc(bas(ben.ad)) + '</span><span class="ad">' + esc(ben.ad) + '</span></button>' +
      '</div></div>' +
      '<div class="zr-menu gizli" id="kisiMenu"><div>' + esc(ben.email) + (ben.ofis ? ' · ' + esc(ben.ofis) : '') + '</div>' +
      '<a href="' + KOK + 'sifre/">Şifremi değiştir</a>' +
      '<button id="cikisBtn">Çıkış yap</button></div>';
    document.body.insertBefore(h, document.body.firstChild);
    var btn = h.querySelector('#kisiBtn'), menu = h.querySelector('#kisiMenu');
    btn.onclick = function (e) {
      e.stopPropagation();
      menu.classList.toggle('gizli');
      btn.setAttribute('aria-expanded', menu.classList.contains('gizli') ? 'false' : 'true');
    };
    document.addEventListener('click', function () { menu.classList.add('gizli'); });
    h.querySelector('#cikisBtn').onclick = function () { sb.auth.signOut().then(function () { location.reload(); }); };
  }

  /* ── favoriler ─────────────────────────────────────── */
  var fav = new Set(), ilanFav = new Set();
  function favAnahtar(t, id) { return t + ':' + id; }
  function takipSayYaz(n) { var e = document.getElementById('takipSay'); if (e) e.textContent = n; }
  function favSayYaz() { var e = document.getElementById('favSay'); if (e) e.textContent = fav.size + ilanFav.size; }
  function favVarMi(t, id) { return t === 'ilan' ? ilanFav.has(String(id)) : fav.has(favAnahtar(t, id)); }
  function favYukle() {
    return Promise.all([sb.rpc('zr_favorilerim'), sb.rpc('zr_ilan_favorilerim')]).then(function (r) {
      fav = new Set(); ilanFav = new Set();
      (r[0].data || []).forEach(function (f) { fav.add(favAnahtar(f.kaynak_tablo, f.kayit_id)); });
      (r[1].data || []).forEach(function (id) { ilanFav.add(String(id)); });
      favSayYaz();
    });
  }
  function favDegistir(btn) {
    var t = btn.getAttribute('data-tablo'), id = btn.getAttribute('data-id');
    btn.disabled = true;
    var istek = t === 'ilan' ? sb.rpc('zr_ilan_favori', { p_id: String(id) }) : sb.rpc('zr_favori', { p_tablo: t, p_kayit: String(id) });
    istek.then(function (r) {
      btn.disabled = false;
      if (r.error) { bildir('Favori kaydedilemedi: ' + (r.error.message || '')); return; }
      bildir(r.data ? 'Favorilere eklendi' : 'Favorilerden çıkarıldı');
      if (t === 'ilan') { if (r.data) ilanFav.add(String(id)); else ilanFav.delete(String(id)); }
      else { var a = favAnahtar(t, id); if (r.data) fav.add(a); else fav.delete(a); }
      document.querySelectorAll('.yildiz[data-tablo="' + t + '"][data-id="' + id + '"]').forEach(function (b) {
        b.classList.toggle('aktif', !!r.data);
        b.setAttribute('aria-pressed', r.data ? 'true' : 'false');
      });
      favSayYaz();
      document.dispatchEvent(new CustomEvent('zr-fav', { detail: { tablo: t, id: id, durum: !!r.data } }));
    });
  }
  function yildizHtml(tablo, id, etiket) {
    var a = favVarMi(tablo, id);
    return '<button class="yildiz' + (etiket ? ' yildiz-etiketli' : '') + (a ? ' aktif' : '') + '" data-tablo="' + tablo + '" data-id="' + esc(id) + '" aria-pressed="' + a + '"' +
      (etiket ? '' : ' aria-label="Favorilere ekle / çıkar"') + '>' + YILDIZ + (etiket ? '<span>' + esc(etiket) + '</span>' : '') + '</button>';
  }

  /* ── talep metni (mail) ────────────────────────────── */
  var detayOnbellek = {};
  function detayGetir(id, tur) {
    tur = tur || 'talep';
    var a = tur + ':' + id;
    if (detayOnbellek[a]) return Promise.resolve(detayOnbellek[a]);
    return sb.rpc(tur === 'portfoy' ? 'zr_portfoy_detay' : 'zr_talep_detay', { p_id: String(id) }).then(function (r) {
      if (r.error) throw r.error;
      detayOnbellek[a] = r.data || {};
      return detayOnbellek[a];
    });
  }
  function detayDoldur(kap, id, tur) {
    if (kap.getAttribute('data-dolu')) return;
    kap.textContent = 'Yükleniyor…';
    detayGetir(id, tur).then(function (d) {
      kap.setAttribute('data-dolu', '1');
      var konu = htmlMetin(d.mail_konusu), ic = htmlMetin(d.mail_icerigi);
      kap.innerHTML = (konu ? '<div class="konu">' + esc(konu) + '</div>' : '') + esc(ic || 'Metin yok.');
    }).catch(function () { kap.textContent = 'Metin alınamadı.'; });
  }

  /* ── talep listesi + mükerrer birleştirme ──────────── */
  var listeOnbellek = {};
  function liste(tur, gun) {
    var anahtar = gun <= 60 ? 60 : 190;
    var buyuk = listeOnbellek[tur + ':190'];
    if (buyuk) return Promise.resolve(buyuk);
    if (listeOnbellek[tur + ':' + anahtar]) return Promise.resolve(listeOnbellek[tur + ':' + anahtar]);
    return sb.rpc(tur === 'portfoy' ? 'zr_portfoyler' : 'zr_talepler', { p_gun: anahtar }).then(function (r) {
      if (r.error) throw r.error;
      var l = mukerrerBirlestir(r.data || []);
      l.forEach(function (v) { v._tur = tur; v._deger = tur === 'portfoy' ? v.fiyat : v.max_butce; });
      listeOnbellek[tur + ':' + anahtar] = l;
      return l;
    });
  }
  function talepler(gun) { return liste('talep', gun); }
  var KAPALI_KELIME = ['kapalı', 'kapandı', 'kapatıldı', 'ilanda yok'];
  function kapaliMi(v) {
    if (!String(v.ilan_linki || '').trim()) return true;
    var m = trKucuk([v.ozet, v.ozellikler].join(' '));
    return KAPALI_KELIME.some(function (k) { return m.indexOf(k) >= 0; });
  }
  var BOS_MD5 = 'd41d8cd98f00b204e9800998ecf8427e';
  function mukerrerBirlestir(satirlar) {
    var pencere = 14 * 86400000, gruplar = [], indeks = {};
    satirlar.forEach(function (v) { v._t = v.tarih ? new Date(v.tarih).getTime() : 0; });
    satirlar.sort(function (a, b) { return b._t - a._t; });
    satirlar.forEach(function (v) {
      var g = norm(isimAyikla(v.talep_eden_danisan)), anahtarlar = [];
      if (g) {
        if (v.govde && v.govde !== BOS_MD5) anahtarlar.push('g|' + g + '|' + v.govde);
        var il = ilceleri(v).map(norm).sort().join(',');
        var ortak = [norm(v.islem_tipi), norm(v.mulk_tipi), il, norm(v.oda_sayisi_m2), norm(v.max_butce || v.fiyat)].join('|');
        if (norm(v.bolge_mahalle)) anahtarlar.push('y|' + g + '|' + ortak + '|' + norm(v.bolge_mahalle));
        else if (norm(v.ozet).length >= 15) anahtarlar.push('o|' + g + '|' + ortak + '|' + norm(v.ozet));
      }
      var bulunan = null;
      for (var i = 0; i < anahtarlar.length && bulunan === null; i++) {
        (indeks[anahtarlar[i]] || []).some(function (gi) {
          if (gruplar[gi]._t - v._t <= pencere) { bulunan = gi; return true; }
          return false;
        });
      }
      if (bulunan === null) {
        v._adet = 1; bulunan = gruplar.length; gruplar.push(v);
      } else {
        gruplar[bulunan]._adet++;
      }
      anahtarlar.forEach(function (a) { (indeks[a] = indeks[a] || []).push(bulunan); });
    });
    return gruplar;
  }

  /* ── talep kartı ───────────────────────────────────── */
  function talepKarti(v) { return kart(v, 'talep'); }
  function kart(v, tur) {
    tur = tur || v._tur || 'talep';
    var portfoy = tur === 'portfoy', tablo = portfoy ? 'portfoyler' : 'alici_talepleri';
    var islem = islemNorm(v);
    var rozet = islem === 'Satılık' ? 'r-satilik' : islem === 'Kiralık' ? 'r-kiralik' : 'r-belirsiz';
    var yeni = v._t && (Date.now() - v._t) < 86400000;
    var kay = kaynakEtiket(v);
    var mahalle = String(v.bolge_mahalle || '').trim();
    var mulk = String(v.mulk_tipi || '').trim() || 'Belirsiz';
    var oda = String(v.oda_sayisi_m2 || '').trim() || '-';
    var baslik = String(v.ozet || v.ozel_kriterler || v.ozellikler || '').trim() || mulk;
    var ilceY = ilceleri(v).join(', ');
    return '<article class="kart ' + (islem === 'Satılık' ? 't-satilik' : islem === 'Kiralık' ? 't-kiralik' : 't-belirsiz') + '">' +
      '<div class="kart-bas"><div class="kart-ust"><span class="rozet ' + rozet + '">' + esc(islem === 'Belirsiz' ? 'Belirsiz' : (portfoy ? islem : islem + ' arayışı')) + '</span>' +
      (yeni ? '<span class="yeni-rozet">YENİ</span>' : '') +
      '<span class="kart-zaman">' + esc(zamanYaz(v.tarih)) + (v._adet > 1 ? ' · <b title="Aynı talep ' + v._adet + ' kez gönderildi">×' + v._adet + '</b>' : '') + '</span>' +
      yildizHtml(tablo, v.id) + '</div>' +
      '<div class="kart-baslik">' + esc(baslik) + '</div></div>' +
      (portfoy && /^https?:\/\//i.test(String(v.ilan_linki || '').trim()) ? '<a class="ilan-link" href="' + esc(String(v.ilan_linki).trim()) + '" target="zr_ilan">↗ İlana git</a>' : '') +
      '<div class="kart-alt">' + esc([ilceY, mahalle, mulk, oda].filter(Boolean).join(' · ')) + '</div>' +
      '<div class="kart-deger">' + (portfoy ? (islem === 'Kiralık' ? 'Kira' : 'Fiyat') : (islem === 'Kiralık' ? 'Kira bütçesi' : 'Bütçe')) + ': <b>' + esc(butceYaz(portfoy ? v.fiyat : v.max_butce)) + '</b></div>' +
      '<div class="kart-dip"><span>' + esc(isimAyikla(v.talep_eden_danisan) || '-') +
      (String(v.iliski_tipi || '').toLowerCase() === 'kopru' ? ' <span class="kopru">(Köprü)</span>' : '') + '</span>' +
      '<span class="kaynak ' + (kay === 'Zeta' ? 'k-zeta' : 'k-startkey') + '">' + kay + '</span></div>' +
      (iletisimHtml(v) ? '<div class="iletisim">' + iletisimHtml(v) + '</div>' : '') +
      '<details class="metin" data-tur="' + tur + '" data-id="' + esc(v.id) + '"><summary>' + (portfoy ? 'Paylaşım metnini gör' : 'Talep metnini gör') + '</summary><div class="metin-ic"></div></details>' +
      '</article>';
  }

  // Genel olay dinleyicileri (yıldız + metin aç)
  document.addEventListener('click', function (e) {
    var y = e.target.closest && e.target.closest('.yildiz');
    if (y) { e.preventDefault(); e.stopPropagation(); favDegistir(y); }
  });
  document.addEventListener('toggle', function (e) {
    var d = e.target;
    if (d.tagName === 'DETAILS' && d.classList.contains('metin') && d.open) detayDoldur(d.querySelector('.metin-ic'), d.getAttribute('data-id'), d.getAttribute('data-tur'));
  }, true);

  /* ── başlat ────────────────────────────────────────── */
  function basla(aktif) {
    return sb.auth.getSession().then(function (r) {
      if (!r.data.session) { girisEkrani(); return new Promise(function () {}); }
      var md = r.data.session.user.user_metadata || {};
      if (md.sifre_degistir) { location.href = KOK + 'sifre/?ilk=1'; return new Promise(function () {}); }
      return sb.rpc('zr_ben').then(function (b) {
        var ben = b.data || {};
        if (b.error || !ben.yetkili) {
          document.body.innerHTML = '<div class="giris-zemin"><div class="giris"><div class="marka">' + LOGO + '<b>Zeta Radar</b></div>' +
            '<div class="mesaj hata-m">' + esc((ben.email || 'Bu hesap') + ' Zeta Radar kişi listesinde yok. Meltem Bulu’ya yaz.') + '</div>' +
            '<button class="btn" id="cikis2">Çıkış yap</button></div></div>';
          document.getElementById('cikis2').onclick = function () { sb.auth.signOut().then(function () { location.reload(); }); };
          return new Promise(function () {});
        }
        ustBar(aktif, ben);
        sb.rpc('zr_fsbo_takip_sayim').then(function (t) { takipSayYaz(t.error ? '·' : t.data); });
        return favYukle().then(function () { return ben; });
      });
    });
  }

  window.ZR = {
    sb: sb, KOK: KOK, IZMIR_ILCELERI: IZMIR_ILCELERI, basla: basla, esc: esc, norm: norm, trKucuk: trKucuk,
    ilceNorm: ilceNorm, ilceleri: ilceleri, anaIlce: anaIlce, ilceRenk: ilceRenk, isimAyikla: isimAyikla,
    islemNorm: islemNorm, kaynakEtiket: kaynakEtiket, butceSayi: butceSayi, butceYaz: butceYaz,
    zamanYaz: zamanYaz, iletisimHtml: iletisimHtml, epostaAyikla: epostaAyikla, htmlMetin: htmlMetin, bildir: bildir, talepler: talepler, liste: liste, kart: kart, kapaliMi: kapaliMi, talepKarti: talepKarti,
    yildizHtml: yildizHtml, detayDoldur: detayDoldur, detayGetir: detayGetir,
    takipSayYaz: takipSayYaz,
    favVar: function (t, id) { return favVarMi(t, id); },
    favListe: function () { return Array.from(fav); }
  };
})();
