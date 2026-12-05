"""Minimização do texto antes do provedor (planos/sintese.md, S3.4; regra 21 da tabela 1.3).

Documentos de identificação, endereços e filiação nunca vão ao provedor. Dois mecanismos, deterministas:
- os dados que o próprio processo guarda (sintese.fonte.dados_sensiveis), mascarados pelo valor exato,
  aceitando pontuação e espaços entre os dígitos e maiúsculas/minúsculas nos nomes;
- padrões genéricos: CPF e CNPJ formatados (ou CPF com dígitos verificadores válidos), CEP, e-mail, telefone.

Limitação conhecida: RG, endereço e filiação que o processo não guarda só saem se baterem num padrão.
"""

import re

MASCARAS = {
    'documento': '[DOCUMENTO]', 'filiacao': '[FILIAÇÃO]', 'endereco': '[ENDEREÇO]', 'cep': '[CEP]',
    'cpf': '[CPF]', 'cnpj': '[CNPJ]', 'email': '[E-MAIL]', 'telefone': '[TELEFONE]',
}
_SEPARADOR = r'[\s./-]?'
_CNPJ = re.compile(r'\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b')
_CPF = re.compile(r'\b\d{3}\.\d{3}\.\d{3}-\d{2}\b')
_ONZE_DIGITOS = re.compile(r'(?<![\d.])\d{11}(?![\d.])')
_CEP = re.compile(r'\b\d{2}\.?\d{3}-\d{3}\b')
_EMAIL = re.compile(r'\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b')
_TELEFONE = re.compile(r'(?:\(\d{2}\)\s?|\b\d{2}\s)?\b9?\d{4}-\d{4}\b')


def _cpf_valido(digitos):
    if len(set(digitos)) == 1:
        return False
    for n in (9, 10):
        soma = sum(int(d) * (n + 1 - i) for i, d in enumerate(digitos[:n]))
        if (soma * 10 % 11) % 10 != int(digitos[n]):
            return False
    return True


def _padrao_de_codigo(codigo):
    """Regex do código com pontuação opcional entre os caracteres (12345678909 casa 123.456.789-09)."""
    limpo = re.sub(r'[\s./-]', '', codigo)
    if len(limpo) < 5:  # curtos demais: casariam números quaisquer
        return None
    return r'(?<![\w])' + _SEPARADOR.join(re.escape(c) for c in limpo) + r'(?![\w])'


def _padrao_de_texto(texto):
    partes = texto.split()
    if not partes or len(texto.strip()) < 6:
        return None
    return r'(?<![\w])' + r'\s+'.join(re.escape(p) for p in partes) + r'(?![\w])'


def minimizar(texto, sensiveis=None):
    """O texto com os dados sensíveis trocados por marcadores ([CPF], [FILIAÇÃO], ...)."""
    if not texto:
        return texto
    if sensiveis is not None:
        grupos = (('documento', sensiveis.documentos, _padrao_de_codigo),
                  ('cep', sensiveis.ceps, _padrao_de_codigo),
                  ('filiacao', sensiveis.filiacao, _padrao_de_texto),
                  ('endereco', sensiveis.enderecos, _padrao_de_texto))
        for tipo, valores, padrao in grupos:
            # Os mais longos primeiro: "Rua A, 10" antes de "Rua A".
            for valor in sorted(valores, key=len, reverse=True):
                if regex := padrao(valor):
                    texto = re.sub(regex, MASCARAS[tipo], texto, flags=re.IGNORECASE)
    texto = _CNPJ.sub(MASCARAS['cnpj'], texto)
    texto = _CPF.sub(MASCARAS['cpf'], texto)
    texto = _ONZE_DIGITOS.sub(lambda m: MASCARAS['cpf'] if _cpf_valido(m.group()) else m.group(), texto)
    texto = _CEP.sub(MASCARAS['cep'], texto)
    texto = _EMAIL.sub(MASCARAS['email'], texto)
    texto = _TELEFONE.sub(MASCARAS['telefone'], texto)
    return texto
