# EggyAI: Plotteriet

Smid et par ord ind, få en scene, ret den, gem den, og lad figurerne huske den.
*Throw in a few words, get a scene, fix it, keep it, and let the characters remember it.*

**Tidlig version (0.1).** Siden er på dansk.

## Sådan
1. Start **Ollama** eller **LM Studio** med en model. Qwen3.5 9B er bedst af dem, der er prøvet. 4B skriver tit forkert dansk.
2. Kør `EggyAI.exe`. Siden åbner på `http://127.0.0.1:3691`.
3. Skriv en idé, vælg hvem der er med, og tryk **Skriv en scene**.

## Godt at vide
- Figurerne er almindelige tekstfiler i `eggyai-data/figurer`. De kan rettes i hånden og bruges af andre programmer.
- Hjernen lærer tonen af scener mærket **Den var god**. Der følger syv håndskrevne med, og dine egne tæller mest.
- Programmet foreslår minder, og du bestemmer, hvad der bliver husket. Kun de figurer, der var der, får det at vide.
- Intet bliver sendt andre steder hen end til den hjerne, du selv har tændt. Ingen konto og ingen telemetri.
- En lille model skriver også noget vrøvl. Det er derfor, der er en **Ret**-knap.

GPLv3. En del af BAWK Collective.
