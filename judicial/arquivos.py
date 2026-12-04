"""Nome de arquivo seguro para um documento (download e armazenamento)."""

import mimetypes
import re


def nome_de_arquivo(nome, mimetype):
    """Só ASCII (letras, dígitos, _ . -), até 80 caracteres, com a extensão do tipo (.html, não .htm)."""
    base = re.sub(r'[^\w.-]+', '_', nome or '', flags=re.ASCII).strip('._')[:80] or 'documento'
    extensao = mimetypes.guess_extension(mimetype) or ''
    if extensao == '.htm':
        extensao = '.html'
    return base if base.lower().endswith(extensao) else base + extensao
