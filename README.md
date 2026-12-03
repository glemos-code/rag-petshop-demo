<details>
<summary><b>🇧🇷 Versão em português</b> (clique para abrir)</summary>

### RAG Pet Shop · chatbot que responde com base nos documentos da empresa

Demo de um assistente com **RAG (Retrieval-Augmented Generation)**: ele lê os documentos de um negócio (FAQ, tabela de preços, políticas), encontra os trechos certos para cada pergunta e responde **citando a fonte**. Quando a resposta não está nos documentos, ele diz **"não sei"** em vez de inventar.

> A empresa "Pet Shop Patinhas" é **fictícia**. Os documentos em `docs/` foram escritos para a demo.

#### O problema
Pequenos negócios respondem as mesmas perguntas o dia todo (preço, horário, vacina, cancelamento). Um chatbot genérico inventa respostas, e um chatbot de regras fixas quebra quando a pergunta vem com outras palavras. O RAG resolve as duas coisas: entende a pergunta pelo significado e só responde com o que está escrito nos documentos.

#### Como funciona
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

#### Endpoints (FastAPI)
| Rota | O que faz |
|---|---|
| `POST /ask` | `{"question": "..."}` → resposta + fontes (JSON) |
| `POST /ask/stream` | mesma coisa em **streaming** (uma linha JSON por evento: fontes, pedaços da resposta, fim) |
| `POST /ingest` | upload de `.md`, `.txt` ou `.pdf`, que entra no índice na hora. **Só com o header `X-Admin-Token`**; sem `ADMIN_TOKEN` no `.env`, a rota fica desligada |
| `GET /health` | quantos trechos estão indexados e se o LLM está configurado |
| `GET /` | página de chat simples para testar |

#### Testes
`pytest`: **21 testes**, todos passando.
- 7 perguntas reais do negócio trazem o trecho certo em 1º lugar (incluindo "Aceita pix?", que só passa com a busca híbrida)
- 3 perguntas fora do assunto (incluindo uma tentativa de "ignore as regras") ficam abaixo da nota mínima
- API com LLM falso: resposta com fontes, "não sei" sem chamar o LLM, streaming, upload protegido por token, limite de tamanho, rate limit e falha do LLM tratada sem derrubar o streaming

#### Segurança
Riscos cobertos (prompt injection, envenenamento da base, força bruta, arquivo-bomba, abuso de custo, XSS, segredos), o que cada proteção faz, o teste que a garante e o que ainda falta para produção: **[SECURITY.md](SECURITY.md)**.

#### Como rodar
```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (Linux/Mac: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env          # e preencha GROQ_API_KEY (chave grátis em console.groq.com)
uvicorn app.main:app --reload
```
Abra http://localhost:8000. Para os testes: `pytest` (não precisa de chave).

#### Próximos passos (versão de produção)
- pgvector no lugar do índice em memória, com Docker Compose
- widget React embutível e painel admin (documentos, conversas, prompt)
- OCR para PDFs escaneados e leitura de DOCX e URLs
- avaliação automática das respostas (conjunto de perguntas e respostas esperadas)

#### Autor
Guilherme ([@glemos-code](https://github.com/glemos-code) · [LinkedIn](https://www.linkedin.com/in/guilhermelemossilva/)) · engenheiro de software (6 anos de back-end em Java/Spring, pós-graduação em Engenharia de IA).

</details>

# RAG Pet Shop · a chatbot that answers from the company's own documents

Demo of an assistant built with **RAG (Retrieval-Augmented Generation)**: it reads a business's documents (FAQ, price list, policies), finds the right passages for each question and answers **citing its sources**. When the answer is not in the documents, it says **"I don't know"** instead of making something up.

> "Pet Shop Patinhas" is a **fictional** Brazilian business. The documents in `docs/` were written for this demo, so the bot answers in Portuguese.

## The problem
Small businesses answer the same questions all day (prices, opening hours, vaccines, cancellations). A generic chatbot makes answers up, and a rule-based chatbot breaks when the question is phrased differently. RAG solves both: it understands the question by meaning and only answers with what is written in the documents.

## How it works
```
documents ──► chunks by section ──► embeddings (local) ──► index
                                                            │
question ──► hybrid search (semantic + keyword) ◄───────────┘
              │
              ├─ score below the minimum ──► "I don't know" (the LLM is not even called)
              └─ relevant chunks ──► LLM (Groq) ──► answer with [1], [2] + sources
```

| Decision | Why |
|---|---|
| Chunks by section (`##`) for `.md`, overlapping window for `.txt`/`.pdf` | the answer is not cut in half |
| Local embeddings (fastembed, multilingual model) | free, and documents are not sent anywhere during indexing |
| **Hybrid search**: cosine + keyword | with embeddings alone, "Aceita pix?" ("Do you take Pix?") returned the wrong passage (score 0.26); with hybrid search it goes to "payment methods" (0.47) |
| Minimum score before the LLM | off-topic questions become "I don't know" at no API cost |
| Prompt treats documents as **data**, not instructions | basic defense against prompt injection |
| Per-IP rate limit and a 500-character question limit | protection against abuse and cost |
| Upload only with an admin token (24+ characters), its own rate limit checked before the token (wrong guesses count too) and caps (5 MB, 50 pages, 200k characters, 300 chunks per file, 2k in the index) | otherwise anyone could "poison" the knowledge base with instructions hidden in a document, or exhaust memory |
| Index behind an interface (`VectorIndex`) | in production, the same interface moves to **pgvector** |

## Endpoints (FastAPI)
| Route | What it does |
|---|---|
| `POST /ask` | `{"question": "..."}` → answer + sources (JSON) |
| `POST /ask/stream` | the same, **streamed** (one JSON line per event: sources, answer chunks, end) |
| `POST /ingest` | uploads a `.md`, `.txt` or `.pdf` file into the index right away. **Requires the `X-Admin-Token` header**; without `ADMIN_TOKEN` in `.env`, the route is disabled |
| `GET /health` | how many chunks are indexed and whether the LLM is configured |
| `GET /` | a simple chat page for testing |

## Tests
`pytest`: **21 tests**, all passing.
- 7 real business questions return the right passage first (including "Aceita pix?", which only passes with hybrid search)
- 3 off-topic questions (including an "ignore the rules" attempt) stay below the minimum score
- API with a fake LLM: answer with sources, "I don't know" without calling the LLM, streaming, token-protected upload, size limit, rate limit, and LLM failures handled without breaking the stream

## Security
Risks covered (prompt injection, knowledge-base poisoning, brute force, zip-bomb-style files, cost abuse, XSS, secrets), what each protection does, the test that guarantees it and what is still missing for production: **[SECURITY.md](SECURITY.md)** (in Portuguese).

## How to run
```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (Linux/Mac: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env          # then fill in GROQ_API_KEY (free key at console.groq.com)
uvicorn app.main:app --reload
```
Open http://localhost:8000. To run the tests: `pytest` (no key needed).

## Next steps (production version)
- pgvector instead of the in-memory index, with Docker Compose
- embeddable React widget and admin panel (documents, conversations, prompt)
- OCR for scanned PDFs, plus DOCX and URL ingestion
- automatic answer evaluation (a set of questions and expected answers)

## Author
Guilherme ([@glemos-code](https://github.com/glemos-code) · [LinkedIn](https://www.linkedin.com/in/guilhermelemossilva/)) · software engineer (6 years of Java/Spring back-end, postgraduate degree in AI Engineering).
