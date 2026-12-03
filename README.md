# RAG Pet Shop · chatbot que responde com base nos documentos da empresa

Demo de um assistente com **RAG (Retrieval-Augmented Generation)**: ele lê os documentos de um negócio (FAQ, tabela de preços, políticas), encontra os trechos certos para cada pergunta e responde **citando a fonte**. Quando a resposta não está nos documentos, ele diz **"não sei"** em vez de inventar.

> A empresa "Pet Shop Patinhas" é **fictícia**. Os documentos em `docs/` foram escritos para a demo.

## O problema
Pequenos negócios respondem as mesmas perguntas o dia todo (preço, horário, vacina, cancelamento). Um chatbot genérico inventa respostas, e um chatbot de regras fixas quebra quando a pergunta vem com outras palavras. O RAG resolve as duas coisas: entende a pergunta pelo significado e só responde com o que está escrito nos documentos.

## Como funciona
```
documentos ──► trechos por seção ──► embeddings (locais) ──► índice
                                                              │
pergunta ──► busca híbrida (significado + palavra-chave) ◄────┘
              │
              ├─ nota abaixo do mínimo ──► "não sei" (o LLM nem é chamado)
              └─ trechos relevantes ──► LLM (Groq) ──► resposta com [1], [2] + fontes
```

| Decisão | Por quê |
|---|---|
| Trechos por seção (`##`) nos `.md`, janela com sobreposição nos `.txt`/`.pdf` | a resposta não fica cortada ao meio |
| Embeddings locais (fastembed, modelo multilíngue) | grátis e sem mandar os documentos para fora na indexação |
| **Busca híbrida**: cosseno + palavra-chave | só com embeddings, "Aceita pix?" trazia o trecho errado (nota 0.26); com a híbrida, vai para "formas de pagamento" (0.47) |
| Nota mínima antes do LLM | pergunta fora do assunto vira "não sei" sem custo de API |
| Prompt com os documentos tratados como **dados**, não instruções | defesa básica contra prompt injection |
| Rate limit por IP e limite de 500 caracteres por pergunta | proteção contra abuso e custo |
| Upload só com token de admin (24+ caracteres), rate limit próprio aplicado antes do token (chutes também contam) e tetos (5 MB, 50 páginas, 200 mil caracteres, 300 trechos por arquivo, 2 mil no índice) | sem isso, qualquer um poderia "envenenar" a base com instruções escondidas num documento ou esgotar a memória |
| Índice atrás de uma interface (`VectorIndex`) | em produção, a mesma interface vai para o **pgvector** |

## Endpoints (FastAPI)
| Rota | O que faz |
|---|---|
| `POST /ask` | `{"question": "..."}` → resposta + fontes (JSON) |
| `POST /ask/stream` | mesma coisa em **streaming** (uma linha JSON por evento: fontes, pedaços da resposta, fim) |
| `POST /ingest` | upload de `.md`, `.txt` ou `.pdf`, que entra no índice na hora. **Só com o header `X-Admin-Token`**; sem `ADMIN_TOKEN` no `.env`, a rota fica desligada |
| `GET /health` | quantos trechos estão indexados e se o LLM está configurado |
| `GET /` | página de chat simples para testar |

## Testes
`pytest`: **21 testes**, todos passando.
- 7 perguntas reais do negócio trazem o trecho certo em 1º lugar (incluindo "Aceita pix?", que só passa com a busca híbrida)
- 3 perguntas fora do assunto (incluindo uma tentativa de "ignore as regras") ficam abaixo da nota mínima
- API com LLM falso: resposta com fontes, "não sei" sem chamar o LLM, streaming, upload protegido por token, limite de tamanho, rate limit e falha do LLM tratada sem derrubar o streaming

## Segurança
Riscos cobertos (prompt injection, envenenamento da base, força bruta, arquivo-bomba, abuso de custo, XSS, segredos), o que cada proteção faz, o teste que a garante e o que ainda falta para produção: **[SECURITY.md](SECURITY.md)**.

## Como rodar
```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (Linux/Mac: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env          # e preencha GROQ_API_KEY (chave grátis em console.groq.com)
uvicorn app.main:app --reload
```
Abra http://localhost:8000. Para os testes: `pytest` (não precisa de chave).

## Próximos passos (versão de produção)
- pgvector no lugar do índice em memória, com Docker Compose
- widget React embutível e painel admin (documentos, conversas, prompt)
- OCR para PDFs escaneados e leitura de DOCX e URLs
- avaliação automática das respostas (conjunto de perguntas e respostas esperadas)

## Autor
Guilherme ([@glemos-code](https://github.com/glemos-code)) · engenheiro de software (6 anos de back-end em Java/Spring, pós-graduação em Engenharia de IA).
