"""Restauração de fotos sem reconstrução generativa: limpa, corrige e aumenta o que já está na foto.

analise   -> o que a foto precisa (cor, ruído, manchas, tamanho, rostos)
danos     -> manchas de cor, mofo, pontos e riscos finos (só áreas pequenas são preenchidas)
cor       -> amarelado, balanço de branco, exposição, contraste, tom sépia/P&B
nitidez   -> ruído e nitidez moderada, sem halos
ampliar   -> Real-ESRGAN 2x / 4x em blocos
rostos    -> GFPGAN opcional, com intensidade, por rosto e com conferência de semelhança
qualidade -> confere proporção, cor, halos e mudanças nos rostos
pipeline  -> os três modos (fiel, equilibrada, intensa)
"""
