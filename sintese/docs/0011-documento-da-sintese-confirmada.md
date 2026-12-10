# 0011. Documento da síntese confirmada em Markdown e PDF, gerado na hora pelo fpdf2

- **Status:** Aceita (implementada em 2026-12-10: `sintese/documento.py`; `sintese/views.py`, `baixar`;
  `sintese/urls.py`; `templates/sintese/execucao.html` e `sintese.html`; `requirements.txt`)
- **Data:** 2026-12-10
- **Origem:** pedido do responsável pelo projeto: ao confirmar uma síntese gerada, o sistema disponibiliza um
  documento MD/PDF com o que foi gerado. A forma de gerar o PDF (fpdf2) foi escolha do responsável.

## Contexto

A confirmação ([0003](0003-confirmacao-como-estado-persistido.md)) encerra a execução em CONFIRMADA, mas a
síntese só podia ser lida na tela. Para levá-la a outro lugar (autos, manifestação, arquivo pessoal), o
usuário precisa de um arquivo. O projeto não tinha como gerar PDF: o pypdf só lê e manipula arquivos.

## Decisão

- Na execução CONFIRMADA, a tela da execução mostra "Baixar PDF" e "Baixar Markdown", e o histórico do
  processo mostra os links "PDF · MD". A mensagem da confirmação avisa que o documento está disponível.
- O documento é da versão que a decisão CONFIRMAR registrou (`DecisaoGate.versao_resultante`), com o texto
  da tela (`montagem.legivel`: citações "[evento N.S, arquivo]", nunca o `id_documento`) e uma seção final
  "Confirmação": quem confirmou e quando, a versão e a origem (gerada ou editada), a execução, o ambiente e
  o escore da verificação.
- O documento é gerado a cada pedido, não é gravado: a versão e a decisão são imutáveis, então o resultado
  é sempre o mesmo, e não há arquivo da síntese guardado fora do banco.
- Só o dono baixa (404 para os outros, como as telas, regra R12), só da execução confirmada, com
  `Content-Disposition: attachment` e `Cache-Control: private, no-store`.
- PDF pelo **fpdf2 2.9.0** (29/10/2026), com as dependências **Pillow 13.0.0** (16/10/2026) e **fonttools
  4.69.1** (25/11/2026), pela regra da [ingestao/0012](../../ingestao/docs/0012-versoes-das-dependencias.md):
  publicadas há mais de duas semanas e testadas no Python 3.14 num container descartável. O PDF usa as
  fontes padrão (Helvetica, Windows-1252, que cobre o português, as aspas curvas e o travessão); caractere
  fora dela é aproximado (NFKD) ou vira "?". Desenhado a partir do mesmo subconjunto de Markdown da tela
  (títulos, listas, negrito, parágrafos), sem o modo Markdown do fpdf2, que leria `__` e `--` do texto
  como formatação.

## Alternativas consideradas

- **Gerador de PDF próprio, sem dependência nova:** mais código para manter (tabela de larguras da fonte,
  quebra de linha, páginas) para chegar ao que o fpdf2 já faz.
- **Página de impressão e "Salvar como PDF" no navegador:** sem dependência, mas o PDF dependeria do
  navegador e não seria um arquivo baixado pelo sistema.
- **WeasyPrint ou wkhtmltopdf:** exigem bibliotecas de sistema na imagem; o fpdf2 é só Python.
- **Gravar o documento na confirmação:** guardaria uma cópia da síntese fora do banco sem ganho, já que a
  versão confirmada não muda.
- **Fonte Unicode embutida (DejaVu):** cobriria qualquer caractere, mas traria um arquivo de fonte ao
  repositório; o texto da síntese cabe no Windows-1252.

## Consequências

- Três dependências novas na imagem (fpdf2, Pillow, fonttools); atualizá-las segue a ingestao/0012.
- Mudar o formato do documento muda o arquivo das sínteses já confirmadas na próxima vez que forem
  baixadas (o texto continua o da versão confirmada).
- Um caractere raro fora do Windows-1252 (como um símbolo matemático) sai aproximado no PDF; o Markdown
  traz o texto exato.
