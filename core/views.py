import io
import os
from datetime import datetime
from django.shortcuts import render, redirect
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.conf import settings
from django.views.decorators.http import require_POST
from .forms import TarifeYuklemeForm, FiyatListesiOlusturmaForm
from .services import (
    tarifeleri_karsilastir,
    fiyat_listesi_hazirla,
    fiyat_duzelt,
    grup_kodu_al,
    karsilastirma_tablosu_uret
)
from .models import MusteriKategorisi, HizmetListesi, TarifeKarsilastirma
from decimal import Decimal
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.drawing.image import Image as XLImage
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor, TwoCellAnchor
from openpyxl.drawing.xdr import XDRPositiveSize2D
from openpyxl.utils.units import pixels_to_EMU

# GRUP TANIMLARI
GRUP_TANIMLARI = {
    'İHR': 'İHRACAT İŞLEMLERİ TÜM GÜMRÜKLER İÇİN (HER BEYANNAME)',
    'İTH': 'İTHALAT İŞLEMLERİ (HER BEYANNAME)',
    'TR': 'TRANSİT İŞLEMLERİ',
    'ANT': 'GÜMRÜK ANTREPO İŞLEMLERİ',
    'DAN': 'DANIŞMANLIK ÜCRETLERİ',
    'ÖZ': 'ÖZELLİK ARZ EDEN İŞLEMLER',
    'TRM': 'TARIM İŞLEMLERİ',
    'TSE': 'TSE/TAREKS İŞLEMLERİ',
    'Uİ': 'UZLAŞMA & İTİRAZ İŞLEMLERİ',
    'ODİ': 'OKUYAN DİĞER İŞLEMLER'
}


@require_POST
def kategori_ekle(request):
    ad = request.POST.get('kategori_adi', '').strip()
    if not ad:
        return JsonResponse({'ok': False, 'hata': 'Kategori adı boş olamaz.'}, status=400)
    if MusteriKategorisi.objects.filter(ad__iexact=ad).exists():
        return JsonResponse({'ok': False, 'hata': 'Bu isimde bir kategori zaten mevcut.'}, status=400)

    kat = MusteriKategorisi.objects.create(ad=ad)
    return JsonResponse({'ok': True, 'id': kat.id, 'ad': kat.ad})


@require_POST
def kategori_sil(request):
    kat_id = request.POST.get('kategori_id')
    kat = MusteriKategorisi.objects.filter(id=kat_id).first()
    if not kat:
        return JsonResponse({'ok': False, 'hata': 'Kategori bulunamadı.'}, status=404)
    if kat.ad.strip().lower() == 'genel':
        return JsonResponse({'ok': False, 'hata': "'Genel' varsayılan kategoridir, silinemez."}, status=400)

    kat.delete()
    return JsonResponse({'ok': True})


def anasayfa(request):
    """Fiyat Oluşturma ve Excel İndirme Sayfası"""
    veriler = []
    hata = None
    secili_kategori = None
    su_anki_yil = datetime.now().year
    hedef_yil = su_anki_yil
    onceki_yil = su_anki_yil - 1

    if request.method == 'POST' and 'excel_indir' in request.POST:
        form = FiyatListesiOlusturmaForm()
        try:
            # 1. HTML Formundan Verileri Çek
            kodlar = request.POST.getlist('liste_kod[]')
            hizmetler = request.POST.getlist('liste_hizmet[]')
            fiyatlar = request.POST.getlist('liste_fiyat[]')
            durumlar = request.POST.getlist('liste_durum[]')
            eski_fiyatlar = request.POST.getlist('liste_eski_fiyat[]')
            yil = request.POST.get('hedef_yil_hidden', str(su_anki_yil))
            musteri_ismi = request.POST.get('musteri_ismi', '')

            # 2. Verileri Ayır
            eslesen_rows = []
            eslesmeyen_rows = []

            for k, h, f, d, ef in zip(kodlar, hizmetler, fiyatlar, durumlar, eski_fiyatlar):
                if not k or str(k).strip() in ['-', '', 'nan']:
                    continue
                item = {
                    'kod': str(k).strip(),
                    'hizmet': str(h).strip(),
                    'fiyat': fiyat_duzelt(f),
                    'eski_fiyat': fiyat_duzelt(ef)
                }
                if d == 'Eşleşemeyen':
                    eslesmeyen_rows.append(item)
                else:
                    eslesen_rows.append(item)

            # 3. Excel Workbook Oluştur
            wb = Workbook()

            # --- SAYFA 1: FİYAT LİSTESİ ---
            ws = wb.active
            ws.title = "Fiyat Listesi"

            # -- STİLLER --
            header_font = Font(bold=True, color="FFFFFF")
            header_fill = PatternFill(start_color="000000", end_color="000000", fill_type="solid")
            group_font = Font(bold=True)
            group_fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
            unmatched_header_fill = PatternFill(start_color="F8D7DA", end_color="F8D7DA", fill_type="solid")
            thin_border = Border(
                left=Side(style='thin'), right=Side(style='thin'),
                top=Side(style='thin'), bottom=Side(style='thin')
            )
            no_border = Border()
            yellow_separator_fill = PatternFill(start_color="FFFF00", end_color="FFFF00", fill_type="solid")

            # Sütun Genişlikleri
            ws.column_dimensions['A'].width = 10
            ws.column_dimensions['B'].width = 62
            ws.column_dimensions['C'].width = 17

            # --- ÜST KISIM (HEADER) ---
            ws.append([])
            ws.merge_cells('A1:C1')
            ws.row_dimensions[1].height = 90
            banner_yolu = os.path.join(settings.BASE_DIR, 'resimler', 'fiyat_listesi_banner.jpg')
            if os.path.exists(banner_yolu):
                banner_img = XLImage(banner_yolu)
                # A1'in sol üst köşesinden (col=0, row=0) C1'in sağ alt köşesine (col=3, row=1) tam kapla
                banner_baslangic = AnchorMarker(col=0, colOff=0, row=0, rowOff=0)
                banner_bitis = AnchorMarker(col=3, colOff=0, row=1, rowOff=0)
                banner_img.anchor = TwoCellAnchor(editAs='twoCell', _from=banner_baslangic, to=banner_bitis)
                ws.add_image(banner_img)

            ws.append([])
            ws.merge_cells('A2:C2')
            tarih_str = datetime.now().strftime('%d.%m.%Y')
            tarih_hucre = ws['A2']
            tarih_hucre.value = f"Tarih: {tarih_str}"
            tarih_hucre.alignment = Alignment(horizontal='right', vertical='center')
            tarih_hucre.font = Font(bold=True)

            ws.append([])
            ws.merge_cells('A3:C3')
            musteri_satiri = ws['A3']
            if musteri_ismi:
                icerik = f"{musteri_ismi}\nGümrük Müşavirliği Ücret Tarifesi - {yil}"
            else:
                icerik = f"Gümrük Müşavirliği Ücret Tarifesi - {yil}"
            musteri_satiri.value = icerik
            musteri_satiri.font = Font(bold=True, size=20)
            musteri_satiri.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            ws.row_dimensions[3].height = 86.25

            # --- BÖLÜM 1: EŞLEŞENLER TABLOSU ---
            headers = ['KOD', 'HİZMET KONUSU', f'{yil} YILI ÜCRETLENDİRME']
            ws.append(headers)

            for cell in ws[4]:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
                cell.border = thin_border

            son_grup = None

            for row_data in eslesen_rows:
                kod = row_data['kod']
                prefix = kod.split('-')[0] if '-' in kod else kod
                grup_kodu = 'ÖZ' if prefix in ['ÖZ', 'SB'] else prefix

                if grup_kodu != son_grup:
                    aciklama = GRUP_TANIMLARI.get(grup_kodu, f'{grup_kodu} İşlemleri')
                    ws.append([grup_kodu, aciklama, ''])
                    current_row = ws.max_row
                    for col in range(1, 4):
                        cell = ws.cell(row=current_row, column=col)
                        cell.fill = group_fill
                        cell.font = group_font
                        cell.border = thin_border
                        cell.alignment = Alignment(vertical='center', wrap_text=True)
                    son_grup = grup_kodu

                fiyat_val = row_data['fiyat']
                if fiyat_val == 0:
                    fiyat_val = ""

                ws.append([row_data['kod'], row_data['hizmet'], fiyat_val])
                current_row = ws.max_row
                for col in range(1, 4):
                    cell = ws.cell(row=current_row, column=col)
                    cell.border = thin_border
                    if col == 2:
                        cell.alignment = Alignment(wrap_text=True, vertical='center')
                    elif col == 3:
                        cell.alignment = Alignment(horizontal='right', vertical='center')
                        if isinstance(fiyat_val, (int, float)):
                            cell.number_format = '#,##0.00'
                    else:
                        cell.alignment = Alignment(vertical='center')

            # --- DİPNOTLAR ---
            dipnotlar = [
                "Fiyatlarımıza KDV dahil değildir.",
                "Firma adına yapılacak resmi masraflar (Ordino, Ardiye, Navlun Ödemesi, KKDF, KDV, Gümrük Vergisi, İtkib Nisbi Aidat, vs. ücretler) peşin tahsil edilecektir.",
                "Şubelerimizin olmadığı yerlerde yapılan gümrük işlemleri için ücret tarifesinin 50% fazlası uygulanır. (Yol, konaklama, yemek masrafları hariç)",
                "Verilen tarife resmi kurumların çalışma saatleri içerisinde verilen hizmetler için belirlenmiştir. Mesaili işlemlerde %40 ek hizmet bedeli faturalandırılacaktır.",
                f"İşbu teklif 31.12.{yil} tarihine kadar geçerlidir."
            ]

            for not_maddesi in dipnotlar:
                ws.append([f"- {not_maddesi}"])
                curr = ws.max_row
                ws.merge_cells(f'A{curr}:C{curr}')
                ws.row_dimensions[curr].height = 27
                merged_cell = ws.cell(row=curr, column=1)
                merged_cell.alignment = Alignment(horizontal='left', vertical='center', wrap_text=True)
                merged_cell.font = Font(size=10, bold=True)
                merged_cell.border = no_border

            # --- SARI AYRAÇ SATIRI ---
            sep_row = ws.max_row + 1
            ws.append([])
            ws.merge_cells(f'A{sep_row}:C{sep_row}')
            for col in range(1, 4):
                cell = ws.cell(row=sep_row, column=col)
                cell.fill = yellow_separator_fill
                cell.border = no_border

            # --- İLETİŞİM BİLGİLERİ ---
            adres_bilgisi = "Adres: OKUYAN GÜMRÜK MÜŞAVİRLİĞİ LİMİTED ŞİRKETİ YENİBOSNA MERKEZ MAHALLESİ 29 EKİM CADDE NO: 11/C ARSLAN PLAZA BAHÇELİEVLER/İST.\nEmail: info@okuyan.com.tr"
            ws.append(['', adres_bilgisi, ''])
            contact_row = ws.max_row
            ws.merge_cells(start_row=contact_row, start_column=2, end_row=contact_row, end_column=3)
            ws.row_dimensions[contact_row].height = 42

            ws.cell(row=contact_row, column=1).border = no_border
            contact_cell = ws.cell(row=contact_row, column=2)
            contact_cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            contact_cell.font = Font(bold=True, size=9)
            ws.cell(row=contact_row, column=2).border = no_border
            ws.cell(row=contact_row, column=3).border = no_border

            logo_yolu = os.path.join(settings.BASE_DIR, 'resimler', 'fiyat_listesi_logo.jpg')
            if os.path.exists(logo_yolu):
                logo_img = XLImage(logo_yolu)
                # 156x102 oranını koruyarak A sütunundaki hücrenin ortasına yerleştir (68x44 px)
                logo_marker = AnchorMarker(
                    col=0,
                    colOff=pixels_to_EMU(3),
                    row=contact_row - 1,
                    rowOff=pixels_to_EMU(6)
                )
                logo_boyut = XDRPositiveSize2D(cx=pixels_to_EMU(68), cy=pixels_to_EMU(44))
                logo_img.anchor = OneCellAnchor(_from=logo_marker, ext=logo_boyut)
                ws.add_image(logo_img)

            # --- SAYFA 2: EŞLEŞEMEYEN HİZMETLER ---
            if eslesmeyen_rows:
                ws2 = wb.create_sheet("Eşleşmeyen Hizmetler")
                ws2.column_dimensions['A'].width = 10
                ws2.column_dimensions['B'].width = 62
                ws2.column_dimensions['C'].width = 17

                unmatched_headers = ['KOD', 'HİZMET KONUSU', 'ESKİ ÜCRETLENDİRME']
                ws2.append(unmatched_headers)

                for col in range(1, 4):
                    cell = ws2.cell(row=1, column=col)
                    cell.fill = unmatched_header_fill
                    cell.font = Font(bold=True)
                    cell.border = thin_border
                    cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)

                for row_data in eslesmeyen_rows:
                    eski_fiyat_val = row_data['eski_fiyat']
                    if eski_fiyat_val == 0:
                        eski_fiyat_val = ""

                    ws2.append([row_data['kod'], row_data['hizmet'], eski_fiyat_val])
                    current_row = ws2.max_row
                    for col in range(1, 4):
                        cell = ws2.cell(row=current_row, column=col)
                        cell.border = thin_border
                        if col == 2:
                            cell.alignment = Alignment(wrap_text=True, vertical='center')
                        elif col == 3:
                            cell.alignment = Alignment(horizontal='right', vertical='center')
                            if isinstance(eski_fiyat_val, (int, float)):
                                cell.number_format = '#,##0.00'
                        else:
                            cell.alignment = Alignment(vertical='center')

            output = io.BytesIO()
            wb.save(output)
            output.seek(0)
            response = HttpResponse(
                output,
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            )
            response['Content-Disposition'] = f'attachment; filename=Fiyat_Listesi_{yil}.xlsx'
            return response

        except Exception as e:
            hata = f"Excel oluşturulurken hata: {str(e)}"
    else:
        form = FiyatListesiOlusturmaForm(request.POST or None, request.FILES or None)
        if request.method == 'POST' and form.is_valid():
            secili_kategori = form.cleaned_data['kategori']
            hedef_yil = form.cleaned_data['yil']
            onceki_yil = hedef_yil - 1
            dosya = request.FILES.get('dosya')
            try:
                path = dosya if dosya else None
                ham_liste = fiyat_listesi_hazirla(hedef_yil, path, kategori=secili_kategori)
                gosterim_listesi = []
                son_grup = None

                for satir in ham_liste:
                    kod = str(satir['kod']).strip()
                    if not kod or kod == '-':
                        continue

                    if satir.get('durum') == 'Eşleşemeyen':
                        grup_kodu = 'EŞLEŞMEYEN'
                        aciklama = 'EŞLEŞMEYEN / KALDIRILAN HİZMETLER'
                    else:
                        prefix = kod.split('-')[0] if '-' in kod else kod
                        grup_kodu = 'ÖZ' if prefix in ['ÖZ', 'SB'] else prefix
                        aciklama = GRUP_TANIMLARI.get(grup_kodu, f'{grup_kodu} İşlemleri')

                    if grup_kodu != son_grup:
                        gosterim_listesi.append({'is_header': True, 'kod': grup_kodu, 'aciklama': aciklama})
                        son_grup = grup_kodu
                    satir['is_header'] = False
                    gosterim_listesi.append(satir)

                veriler = gosterim_listesi
                if not veriler:
                    hata = f"'{secili_kategori.ad}' kategorisi için {hedef_yil} yılına ait kayıtlı tarife bulunamadı."
            except Exception as e:
                hata = f"Hesaplama sırasında hata: {str(e)}"

    return render(request, 'core/fiyat_olusturma.html', {
        'form': form,
        'veriler': veriler,
        'hata': hata,
        'secili_kategori': secili_kategori,
        'hedef_yil': hedef_yil,
        'onceki_yil': onceki_yil
    })


def _karsilastirma_gosterim_hazirla(ham_veriler):
    """Ham karşılaştırma satırlarının arasına sarı grup başlıklarını ekler."""
    gosterim_listesi = []
    son_grup = None
    for satir in ham_veriler:
        satir_kopya = dict(satir)
        yeni_kod = str(satir_kopya['Yeni_Kod']).strip()
        if yeni_kod == '-' or satir_kopya['Durum'] == 'Listeden Çıkarıldı':
            grup_kodu = 'ÇIKARILAN'
            aciklama = 'LİSTEDEN ÇIKARILAN HİZMETLER'
        else:
            grup_kodu = grup_kodu_al(yeni_kod)
            aciklama = GRUP_TANIMLARI.get(grup_kodu, f'{grup_kodu} İşlemleri')

        if grup_kodu != son_grup:
            gosterim_listesi.append({'is_header': True, 'kod': grup_kodu, 'aciklama': aciklama})
            son_grup = grup_kodu
        satir_kopya['is_header'] = False
        gosterim_listesi.append(satir_kopya)
    return gosterim_listesi


def tarife_karsilastirma(request):
    veriler = None
    hata = None
    mesaj = None
    analiz_bilgi = None
    form = TarifeYuklemeForm()
    su_anki_yil = datetime.now().year

    if request.method == 'POST':
        if 'analiz_et' in request.POST:
            form = TarifeYuklemeForm(request.POST, request.FILES)
            if form.is_valid():
                try:
                    tarife_obj = form.save()
                    ham_veriler, yeni_kayitlar, eski_kayitlar, hata = tarifeleri_karsilastir(
                        tarife_obj.eski_yil_dosyasi.path,
                        tarife_obj.yeni_yil_dosyasi.path
                    )
                    if ham_veriler:
                        request.session['gecici_veriler'] = ham_veriler
                        request.session['yeni_kayitlar'] = yeni_kayitlar
                        request.session['eski_kayitlar'] = eski_kayitlar
                        request.session['analiz_yili'] = tarife_obj.yil
                        request.session['analiz_kategori_id'] = tarife_obj.kategori.id
                        request.session['elle_duzelt_koru'] = True
                        return redirect('tarife_karsilastirma')

                except Exception as e:
                    hata = f"Analiz hatası: {str(e)}"

        elif 'kaydet' in request.POST:
            gecici_veriler = request.session.get('gecici_veriler')
            analiz_yili = request.session.get('analiz_yili', su_anki_yil)
            kategori_id = request.session.get('analiz_kategori_id')
            eski_yil = analiz_yili - 1

            if gecici_veriler:
                try:
                    if kategori_id:
                        kategori_obj = MusteriKategorisi.objects.get(id=kategori_id)
                    else:
                        kategori_obj, _ = MusteriKategorisi.objects.get_or_create(ad='Genel')

                    with transaction.atomic():
                        for satir in gecici_veriler:
                            eski_obj = None
                            if satir['Eski_Kod'] != '-':
                                eski_tutar = Decimal(satir['Eski_Fiyat'].replace(',', '')) if satir['Eski_Fiyat'] != '-' else Decimal('0')
                                eski_obj, _ = HizmetListesi.objects.update_or_create(
                                    kategori=kategori_obj,
                                    yil=eski_yil,
                                    hizmet_kodu=satir['Eski_Kod'],
                                    defaults={
                                        'hizmet_adi': satir['Eski_Hizmet'],
                                        'tutar': eski_tutar
                                    }
                                )

                            if satir['Yeni_Kod'] == '-' or satir['Durum'] == 'Listeden Çıkarıldı':
                                if eski_obj:
                                    TarifeKarsilastirma.objects.update_or_create(
                                        yeni_hizmet=None,
                                        eski_hizmet=eski_obj,
                                        defaults={
                                            'tutar_fark': Decimal('0'),
                                            'yuzde_degisim': 0.0,
                                            'durum': satir['Durum']
                                        }
                                    )
                                continue

                            yeni_tutar = Decimal(satir['Yeni_Fiyat'].replace(',', '')) if satir['Yeni_Fiyat'] != '-' else Decimal('0')
                            yeni_obj, _ = HizmetListesi.objects.update_or_create(
                                kategori=kategori_obj,
                                yil=analiz_yili,
                                hizmet_kodu=satir['Yeni_Kod'],
                                defaults={
                                    'hizmet_adi': satir['Yeni_Hizmet'],
                                    'tutar': yeni_tutar
                                }
                            )

                            fark_tutar = Decimal(satir['Fark'].replace(',', '')) if satir['Fark'] != '-' else Decimal('0')
                            degisim_oran = float(satir['Degisim_Yuzde']) if satir['Degisim_Yuzde'] != '-' else 0.0

                            TarifeKarsilastirma.objects.update_or_create(
                                yeni_hizmet=yeni_obj,
                                defaults={
                                    'eski_hizmet': eski_obj,
                                    'tutar_fark': fark_tutar,
                                    'yuzde_degisim': degisim_oran,
                                    'durum': satir['Durum']
                                }
                            )

                    for key in ['gecici_veriler', 'yeni_kayitlar', 'eski_kayitlar', 'analiz_yili', 'analiz_kategori_id']:
                        request.session.pop(key, None)

                    return render(request, 'core/tarife_karsilastirma.html', {
                        'mesaj': f"'{kategori_obj.ad}' kategorisi için {eski_yil}-{analiz_yili} verileri başarıyla kaydedildi!",
                        'form': TarifeYuklemeForm()
                    })
                except Exception as e:
                    hata = f"Veritabanına kaydederken hata oluştu: {str(e)}"

    else:
        # Yalnızca yeni analiz sonrasında veya Elle Düzelt ekranından dönüldüğünde tabloyu göster
        if request.session.pop('elle_duzelt_koru', False):
            ham_veriler = request.session.get('gecici_veriler')
            if ham_veriler:
                veriler = _karsilastirma_gosterim_hazirla(ham_veriler)
                analiz_yili = request.session.get('analiz_yili', su_anki_yil)
                kategori_id = request.session.get('analiz_kategori_id')
                kat_obj = MusteriKategorisi.objects.filter(id=kategori_id).first() if kategori_id else None

                analiz_bilgi = {
                    'kategori': kat_obj.ad if kat_obj else 'Genel',
                    'yil': analiz_yili,
                    'eski_yil': analiz_yili - 1
                }
                if kat_obj:
                    form = TarifeYuklemeForm(initial={'kategori': kat_obj, 'yil': analiz_yili})

                if request.session.pop('manuel_guncellendi', False):
                    mesaj = "Eşleştirmeler güncellendi ve fiyat farkları yeniden hesaplandı. Kontrol ettikten sonra 'Veritabanına Kaydet' butonuna basabilirsiniz."
        else:
            # Sayfa yenilendiğinde (F5) veya menüden girildiğinde geçici oturum verilerini sıfırla
            for key in ['gecici_veriler', 'yeni_kayitlar', 'eski_kayitlar', 'analiz_yili', 'analiz_kategori_id', 'manuel_guncellendi']:
                request.session.pop(key, None)

    return render(request, 'core/tarife_karsilastirma.html', {
        'form': form,
        'veriler': veriler,
        'hata': hata,
        'mesaj': mesaj,
        'analiz_bilgi': analiz_bilgi
    })


def tarife_elle_duzelt(request):
    """Analiz edilen yeni ve eski tarife eşleştirmelerinin elle düzenlendiği sayfa."""
    yeni_kayitlar = request.session.get('yeni_kayitlar')
    eski_kayitlar = request.session.get('eski_kayitlar')

    if not yeni_kayitlar or eski_kayitlar is None:
        return redirect('tarife_karsilastirma')

    if request.GET.get('iptal') == '1':
        request.session['elle_duzelt_koru'] = True
        return redirect('tarife_karsilastirma')

    if request.method == 'POST':
        for y_item in yeni_kayitlar:
            secilen_id = request.POST.get(f"eslesme_{y_item['yeni_id']}", '-')
            y_item['eslesen_eski_id'] = secilen_id if secilen_id != '-' else None

        ham_veriler = karsilastirma_tablosu_uret(yeni_kayitlar, eski_kayitlar)
        request.session['yeni_kayitlar'] = yeni_kayitlar
        request.session['gecici_veriler'] = ham_veriler
        request.session['manuel_guncellendi'] = True
        request.session['elle_duzelt_koru'] = True
        request.session.modified = True
        return redirect('tarife_karsilastirma')

    # GET: Eski hizmetleri kendi gruplarına göre hazırla
    eski_map = {str(item['eski_id']): item for item in eski_kayitlar}
    eski_gruplar_map = {}
    for item in eski_kayitlar:
        eski_gruplar_map.setdefault(item['grup'], []).append(item)

    satirlar = []
    son_grup = None

    for y_item in yeni_kayitlar:
        grup_kodu = y_item['grup']
        if grup_kodu != son_grup:
            aciklama = GRUP_TANIMLARI.get(grup_kodu, f'{grup_kodu} İşlemleri')
            satirlar.append({'is_header': True, 'kod': grup_kodu, 'aciklama': aciklama})
            son_grup = grup_kodu

        secili_id = str(y_item.get('eslesen_eski_id')) if y_item.get('eslesen_eski_id') is not None else '-'
        eslesen_obj = eski_map.get(secili_id) if secili_id != '-' else None

        satirlar.append({
            'is_header': False,
            'yeni_id': y_item['yeni_id'],
            'yeni_kod': y_item['kod'],
            'yeni_ad': y_item['ad'],
            'secili_eski_id': secili_id,
            'eski_ad': eslesen_obj['ad'] if eslesen_obj else '',
            'secenekler': eski_gruplar_map.get(grup_kodu, [])
        })

    analiz_yili = request.session.get('analiz_yili', datetime.now().year)
    kategori_id = request.session.get('analiz_kategori_id')
    kat_obj = MusteriKategorisi.objects.filter(id=kategori_id).first() if kategori_id else None

    analiz_bilgi = {
        'kategori': kat_obj.ad if kat_obj else 'Genel',
        'yil': analiz_yili,
        'eski_yil': analiz_yili - 1
    }

    return render(request, 'core/tarife_elle_duzelt.html', {
        'satirlar': satirlar,
        'eski_kayitlar': eski_kayitlar,
        'analiz_bilgi': analiz_bilgi
    })