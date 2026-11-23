"""Banco de imagens virais no Google Drive.

Lê a pasta "Dicas Essenciais - Virais" (ID em DRIVE_FOLDER_ID) usando
Service Account. Lista imagens disponíveis, escolhe uma (evitando
repetir recentes) e baixa os bytes JPEG prontos pra upload no Facebook.

Também expõe utilitário para normalizar o nome de arquivo em slug, de
modo que a imagem possa ser pareada com a receita correspondente no
sitemap (ex: "Selinho de Marido.jpeg" -> "selinho-de-marido").

Variáveis de ambiente:
    GOOGLE_DRIVE_CREDENTIALS_JSON   — JSON completo da Service Account
                                      (conteúdo do arquivo .json)
"""
from __future__ import annotations

import io
import json
import os
import random
import re
import unicodedata
from dataclasses import dataclass
from typing import Optional

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

DRIVE_FOLDER_ID = "1Ws-KW6WcxKaA4sBHDFZCorkdED4MD0GX"
SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
MIME_IMAGEM = (
    "image/png",
    "image/jpeg",
    "image/webp",
)


@dataclass
class ImagemViral:
    file_id: str
    nome: str
    mime: str


def _cliente():
    """Monta o cliente Drive usando as credenciais da Service Account."""
    cred_json = os.environ.get("GOOGLE_DRIVE_CREDENTIALS_JSON", "").strip()
    if not cred_json:
        raise RuntimeError(
            "GOOGLE_DRIVE_CREDENTIALS_JSON ausente. "
            "Cole o conteúdo do arquivo .json da Service Account no Secret."
        )
    try:
        info = json.loads(cred_json)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"GOOGLE_DRIVE_CREDENTIALS_JSON não é JSON válido: {exc}")
    creds = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def listar_imagens(folder_id: str = DRIVE_FOLDER_ID) -> list[ImagemViral]:
    """Lista todas as imagens (png/jpeg/webp) na pasta do Drive."""
    drive = _cliente()
    mime_q = " or ".join(f"mimeType='{m}'" for m in MIME_IMAGEM)
    query = f"'{folder_id}' in parents and ({mime_q}) and trashed=false"
    resultados: list[ImagemViral] = []
    page_token: Optional[str] = None
    while True:
        resp = drive.files().list(
            q=query,
            fields="nextPageToken, files(id, name, mimeType)",
            pageSize=1000,
            pageToken=page_token,
        ).execute()
        for f in resp.get("files", []):
            resultados.append(
                ImagemViral(file_id=f["id"], nome=f["name"], mime=f["mimeType"])
            )
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return resultados


def baixar_imagem(file_id: str) -> bytes:
    """Baixa os bytes de uma imagem do Drive."""
    drive = _cliente()
    buf = io.BytesIO()
    req = drive.files().get_media(fileId=file_id)
    downloader = MediaIoBaseDownload(buf, req)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    return buf.getvalue()


def escolher_imagem(
    *,
    slugs_recentes: set[str] | None = None,
    seed: int | None = None,
) -> ImagemViral:
    """Escolhe uma imagem aleatória da pasta, evitando as recentemente usadas.

    `slugs_recentes` é um set de nomes de arquivo (sem extensão) que foram
    usadas recentemente — a função tenta evitar reusar essas.
    """
    imagens = listar_imagens()
    if not imagens:
        raise RuntimeError(f"Nenhuma imagem encontrada na pasta Drive {DRIVE_FOLDER_ID}")

    if slugs_recentes:
        disponiveis = [
            i for i in imagens if _nome_sem_ext(i.nome) not in slugs_recentes
        ]
        if disponiveis:
            imagens = disponiveis

    rng = random.Random(seed) if seed is not None else random
    return rng.choice(imagens)


def _nome_sem_ext(nome: str) -> str:
    """'Leite de Passaro.png' -> 'Leite de Passaro'"""
    return nome.rsplit(".", 1)[0] if "." in nome else nome


def slug_from_filename(nome: str) -> str:
    """'Selinho de Marido.jpeg' -> 'selinho-de-marido'.

    - Remove extensão
    - Remove sufixo numérico (ex: 'cuca royal 02' -> 'cuca royal')
    - Remove acentos
    - Lowercase
    - Troca não-alfanumérico por hífen
    """
    base = _nome_sem_ext(nome)
    base = re.sub(r"\s+\d+$", "", base)
    base = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode()
    base = base.lower().strip()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")
    return base


CONECTIVOS_SLUG = frozenset({
    "de", "do", "da", "dos", "das", "com", "para", "por",
    "e", "em", "na", "no", "nas", "nos", "a", "o", "ao",
})


def _palavras_significativas(slug: str) -> set[str]:
    """'bolo-de-leite-condensado' -> {'bolo', 'leite', 'condensado'}."""
    return {
        p for p in slug.split("-")
        if p and p not in CONECTIVOS_SLUG and not p.isdigit() and len(p) >= 2
    }


def slug_bate(slug_img: str, slug_receita: str) -> bool:
    """Decide se o slug de uma imagem corresponde ao slug de uma receita.

    Regra: todas as palavras significativas da imagem precisam aparecer
    no slug da receita (ignorando conectivos como 'de', 'com', 'para').

    Exemplos:
      'leite-de-passaro' vs 'leite-de-passaro'               ✓
      'bolo-leite-condensado' vs 'bolo-de-leite-condensado'  ✓
      'torta-liquidificador' vs 'torta-salgada-liquidificador' ✓
      'selinho-de-marido' vs 'selinho-de-marido-2'           ✓
      'pimentao-com-carne-moida' vs 'pimentao-recheado'      ✗
    """
    if not slug_img or not slug_receita:
        return False
    if slug_img == slug_receita:
        return True
    pal_img = _palavras_significativas(slug_img)
    pal_receita = _palavras_significativas(slug_receita)
    if not pal_img:
        return False
    return pal_img.issubset(pal_receita)


def _score_match(slug_img: str, slug_receita: str) -> int:
    """Pontuação pro desempate quando uma imagem bate com mais de uma receita.

    - Igualdade exata ganha tudo
    - Senão, menor diferença de palavras extras na receita ganha
    - Negativo = não bate
    """
    if slug_img == slug_receita:
        return 1_000_000
    if not slug_bate(slug_img, slug_receita):
        return -1
    pal_img = _palavras_significativas(slug_img)
    pal_receita = _palavras_significativas(slug_receita)
    extras = len(pal_receita - pal_img)
    return 1000 - extras


if __name__ == "__main__":
    import sys
    print(f"Listando imagens em folder_id={DRIVE_FOLDER_ID}...")
    imagens = listar_imagens()
    print(f"Total: {len(imagens)}\n")

    verbose = "--diagnostico" in sys.argv

    # Lista completa com slug derivado
    for img in imagens:
        slug = slug_from_filename(img.nome)
        print(f"  {img.nome:50s}  ->  slug={slug}")

    if not verbose:
        print("\n(Rode com --diagnostico pra ver match com receitas do blog)")
        sys.exit(0)

    # Diagnóstico: cruza com sitemap do blog
    print("\n=== Match com receitas do blog ===\n")
    from sitemap_reader import get_receitas
    receitas = get_receitas()
    receitas_slugs = [r.slug for r in receitas]
    com_match: list[tuple[str, str]] = []
    sem_match: list[str] = []
    for img in imagens:
        slug_img = slug_from_filename(img.nome)
        if slug_img in receitas_slugs:
            com_match.append((img.nome, slug_img))
            continue
        matches = sorted(
            ((_score_match(slug_img, s), s) for s in receitas_slugs if slug_bate(slug_img, s)),
            key=lambda t: -t[0],
        )
        if matches:
            com_match.append((img.nome, matches[0][1]))
        else:
            sem_match.append(img.nome)

    print(f"COM MATCH ({len(com_match)}):")
    for nome, slug in com_match:
        print(f"  ✓ {nome:50s}  ->  {slug}")

    print(f"\nSEM MATCH ({len(sem_match)}):")
    for nome in sem_match:
        print(f"  ✗ {nome}")
