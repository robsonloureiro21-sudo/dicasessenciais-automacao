"""Processamento de imagens pra postagem nas redes sociais.

Objetivo principal: converter a imagem landscape do og:image (1200x630 ou
similar) para o formato VERTICAL 1080x1350 (4:5) que é o que melhor
performa no feed do Facebook e Instagram.

Estratégia: scale-to-fit com padding vertical (letterbox invertido).
Isso preserva o conteúdo original sem cortar partes importantes do prato
nem distorcer proporções.
"""
from __future__ import annotations

import io
from collections import Counter
from dataclasses import dataclass
from typing import Literal

import requests
from PIL import Image, ImageFilter

# Tamanho alvo do Facebook feed (4:5 vertical).
FB_FEED_W = 1080
FB_FEED_H = 1350

PADDING_BRANCO = (255, 255, 255)

TipoFundo = Literal["blur", "cor_dominante", "branco"]


@dataclass
class ImagemProcessada:
    bytes: bytes
    mime: str
    nome: str


def _baixar(url: str) -> Image.Image:
    resp = requests.get(url, timeout=30, stream=True)
    resp.raise_for_status()
    img = Image.open(io.BytesIO(resp.content))
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGB")
    elif img.mode == "RGBA":
        img = img.convert("RGB")
    return img


def _cor_dominante(img: Image.Image, amostra: int = 32) -> tuple[int, int, int]:
    """Retorna o pixel RGB mais comum da imagem (versão reduzida pra ser
    rápida). Boa pra pegar a cor "chefe" de uma foto de comida.
    """
    pequena = img.resize((amostra, amostra), Image.Resampling.LANCZOS)
    pixels = list(pequena.getdata())
    cor = Counter(pixels).most_common(1)[0][0]
    if len(cor) > 3:
        cor = cor[:3]
    return cor


def _ajustar_para_vertical(
    img: Image.Image,
    largura: int = FB_FEED_W,
    altura: int = FB_FEED_H,
    *,
    tipo_fundo: TipoFundo = "cor_dominante",
) -> Image.Image:
    """Escala pra caber em largura x altura, centraliza e preenche o
    espaço vazio conforme tipo_fundo.

    - "blur": versão borrada + escurecida da própria imagem (cinematográfico)
    - "cor_dominante": cor mais presente na imagem (estilo "hard edge" do Robson)
    - "branco": branco liso (estilo instagram)
    """
    orig_w, orig_h = img.size
    escala = min(largura / orig_w, altura / orig_h)
    nova_w = int(round(orig_w * escala))
    nova_h = int(round(orig_h * escala))
    thumb = img.resize((nova_w, nova_h), Image.Resampling.LANCZOS)

    if tipo_fundo == "blur":
        fundo = img.copy()
        esc_cover = max(largura / orig_w, altura / orig_h)
        fw = int(round(orig_w * esc_cover))
        fh = int(round(orig_h * esc_cover))
        fundo = fundo.resize((fw, fh), Image.Resampling.LANCZOS)
        esq = (fw - largura) // 2
        top = (fh - altura) // 2
        fundo = fundo.crop((esq, top, esq + largura, top + altura))
        fundo = fundo.filter(ImageFilter.GaussianBlur(radius=60))
        fundo = Image.eval(fundo, lambda p: int(p * 0.65))
        base = fundo
    elif tipo_fundo == "cor_dominante":
        base = Image.new("RGB", (largura, altura), _cor_dominante(img))
    else:  # "branco"
        base = Image.new("RGB", (largura, altura), PADDING_BRANCO)

    offset_x = (largura - nova_w) // 2
    offset_y = (altura - nova_h) // 2
    base.paste(thumb, (offset_x, offset_y))
    return base


def preparar_para_fanpage(
    url_imagem: str,
    *,
    tipo_fundo: TipoFundo = "cor_dominante",
) -> ImagemProcessada:
    """Download + resize + pad pra 1080x1350. Retorna bytes JPEG prontos pra upload."""
    img = _baixar(url_imagem)
    final = _ajustar_para_vertical(img, tipo_fundo=tipo_fundo)
    buf = io.BytesIO()
    final.save(buf, format="JPEG", quality=90, optimize=True)
    return ImagemProcessada(bytes=buf.getvalue(), mime="image/jpeg", nome="receita.jpg")


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Uso: python image_utils.py <url_imagem> [--fundo=blur|cor_dominante|branco]")
        sys.exit(1)
    url = sys.argv[1]
    tipo_fundo: TipoFundo = "cor_dominante"
    for arg in sys.argv[2:]:
        if arg.startswith("--fundo="):
            tipo_fundo = arg.split("=", 1)[1]  # type: ignore
    img = preparar_para_fanpage(url, tipo_fundo=tipo_fundo)
    saida = f"/tmp/preview_fanpage_{tipo_fundo}.jpg"
    with open(saida, "wb") as f:
        f.write(img.bytes)
    print(f"Imagem 1080x1350 ({tipo_fundo}) gerada em {saida} ({len(img.bytes) // 1024} KB)")
