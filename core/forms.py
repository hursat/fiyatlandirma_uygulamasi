from django import forms
from datetime import datetime
from .models import TarifeDosyasi, MusteriKategorisi


class TarifeYuklemeForm(forms.ModelForm):
    class Meta:
        model = TarifeDosyasi
        fields = ['kategori', 'yil', 'eski_yil_dosyasi', 'yeni_yil_dosyasi']
        widgets = {
            'kategori': forms.Select(attrs={'class': 'form-select'}),
            'yil': forms.NumberInput(attrs={'class': 'form-control'}),
            'eski_yil_dosyasi': forms.FileInput(attrs={'class': 'form-control', 'accept': '.xlsx, .xls'}),
            'yeni_yil_dosyasi': forms.FileInput(attrs={'class': 'form-control', 'accept': '.xlsx, .xls'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['kategori'].empty_label = None
        try:
            genel_kat, _ = MusteriKategorisi.objects.get_or_create(ad='Genel')
            self.fields['kategori'].queryset = MusteriKategorisi.objects.all().order_by('id')
            if not self.is_bound:
                self.fields['kategori'].initial = genel_kat
                self.fields['yil'].initial = datetime.now().year
        except Exception:
            pass


class FiyatListesiOlusturmaForm(forms.Form):
    kategori = forms.ModelChoiceField(
        queryset=MusteriKategorisi.objects.none(),
        empty_label=None,
        label="Müşteri Kategorisi",
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    yil = forms.IntegerField(
        label="Hedef Yıl",
        initial=datetime.now().year,
        widget=forms.NumberInput(attrs={'class': 'form-control'})
    )
    dosya = forms.FileField(
        label="Eski Müşteri Listesi (Opsiyonel)",
        required=False,
        widget=forms.FileInput(attrs={'class': 'form-control', 'accept': '.xlsx, .xls'})
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            genel_kat, _ = MusteriKategorisi.objects.get_or_create(ad='Genel')
            self.fields['kategori'].queryset = MusteriKategorisi.objects.all().order_by('id')
            if not self.is_bound:
                self.fields['kategori'].initial = genel_kat
                self.fields['yil'].initial = datetime.now().year
        except Exception:
            pass