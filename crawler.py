import sqlite3
import os
import requests
from bs4 import BeautifulSoup
import re
from urllib.parse import urljoin
from datetime import datetime
import subprocess
import html 

# Caminho do banco
db_path = r"C:\Users\prisc\OneDrive - tce.mg.gov.br\Projeto_Manuais_Automotivos_IA\data_output\FichasTecnicas\dados.db"

# --- FUNÇÕES DO BANCO DE DADOS (Sem alteração) ---

def get_modelos_completos_do_db(db_path):
    """Verifica o DB e retorna um set de modelos que já têm preço E imagem."""
    if not os.path.exists(db_path):
        print("Banco de dados não encontrado, iniciando do zero.")
        return set()
        
    modelos_completos = set()
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT modelo FROM veiculos
            WHERE preco IS NOT NULL AND (imagem_urls IS NOT NULL AND imagem_urls != '')
        """)
        resultados = cursor.fetchall()
        for (modelo,) in resultados:
            modelos_completos.add(modelo)
        conn.close()
        if modelos_completos:
            print(f"\nModelos já completos no DB (serão ignorados): {modelos_completos}\n")
    except Exception as e:
        print(f"Erro ao ler modelos completos do DB: {e}")
        return set()
        
    return modelos_completos

def criar_tabela():
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS veiculos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            marca TEXT,
            modelo TEXT,
            ano INTEGER,
            manual_url TEXT,
            site_url TEXT,
            imagem_urls TEXT,
            preco REAL
        )
    """)
    conn.commit()
    conn.close()

def salvar_veiculo(marca, modelo, ano, manual_url, site_url, imagens, preco=None):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    imagem_urls = "|".join(imagens) if isinstance(imagens, list) else str(imagens)

    cursor.execute("""
        SELECT id, preco, imagem_urls FROM veiculos
        WHERE marca=? AND modelo=? AND ano=?
    """, (marca, modelo, ano))
    resultado = cursor.fetchone()

    dados_atuais_incompletos = True
    if resultado:
        db_id, db_preco, db_imagens = resultado
        if db_preco is not None and (db_imagens is not None and db_imagens != ''):
            dados_atuais_incompletos = False

    dados_novos_incompletos = True
    if preco is not None and (imagem_urls is not None and imagem_urls != ''):
        dados_novos_incompletos = False

    if not resultado:
        cursor.execute("""
            INSERT INTO veiculos (marca, modelo, ano, manual_url, site_url, imagem_urls, preco)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (marca, modelo, ano, manual_url, site_url, imagem_urls, preco))
        conn.commit()
    elif dados_atuais_incompletos or (not dados_novos_incompletos):
        cursor.execute("""
            UPDATE veiculos 
            SET manual_url = ?, site_url = ?, imagem_urls = ?, preco = ?
            WHERE id = ?
        """, (manual_url, site_url, imagem_urls, preco, resultado[0]))
        conn.commit()
    else:
        pass # Não imprime log para não poluir

    conn.close()

# --- FUNÇÃO GIT (Sem alteração) ---

def git_push_db(db_path, repo_path):
    """
    Faz commit e push automático do banco de dados para o GitHub.
    """
    print(f"Tentando fazer push do banco para o repositório em: {repo_path}")
    
    git_dir = os.path.join(repo_path, '.git')
    if not os.path.isdir(git_dir):
        print(f"Erro: O diretório '{repo_path}' não é um repositório git válido.")
        print("Certifique-se que o REPO_PATH está apontando para a pasta raiz do seu projeto (a que contém a pasta .git).")
        return

    os.chdir(repo_path)
    try:
        subprocess.run(["git", "add", db_path], check=True, capture_output=True, text=True)
        commit_result = subprocess.run(["git", "commit", "-m", "Atualização automática do banco de dados"], capture_output=True, text=True)
        
        if "nothing to commit" in commit_result.stdout or "nada a submeter" in commit_result.stdout:
             print("Banco de dados já está atualizado no git. Nada para enviar.")
             return

        subprocess.run(["git", "push"], check=True, capture_output=True, text=True)
        print("Banco de dados enviado para o GitHub com sucesso!")
    except subprocess.CalledProcessError as e:
        print(f"Erro durante o git push:")
        print(f"STDOUT: {e.stdout}")
        print(f"STDERR: {e.stderr}")
    except Exception as e:
        print(f"Ocorreu um erro inesperado no git: {e}")


# --- CLASSE DO CRAWLER (Com correções) ---

class CheryRunner:
    def __init__(self):
        self.marca = "Chery"
        self.nome_marca = "Chery"
        self.anos_desejados = [str(datetime.now().year), str(datetime.now().year + 1)]
        self.url_base = "https://caoachery.com.br/"
        
        self.ignore_list = set([
            'Ofertas', 'Venda Direta', 'Atendimento ao cliente', 
            'Revisões periódicas', 'Garantia', 'Peças', 'Recall', 
            'Sobre', 'História', 'Prêmios', 'Trabalhe conosco'
        ])
            
    
    def _descobrir_modelos_dinamicamente(self, session):
        """
        ETAPA DE DESCOBERTA: Acessa a página principal e extrai a lista mestre de modelos.
        """
        print("   -> Etapa de Descoberta: Buscando modelos dinamicamente...")
        tarefas = []
        try:
            response_inicial = session.get(self.url_base, timeout=15)
            soup_inicial = BeautifulSoup(response_inicial.content, 'html.parser')
            
            links_modelos = soup_inicial.select('#navbarSupportedContent a.dropdown-item')
            
            for link in links_modelos:
                nome = link.get_text(strip=True)
                href = link.get('href', '#')
                
                if nome in self.ignore_list:
                    continue
                if not href or href.startswith('#') or href.startswith('javascript:'):
                    continue
                    
                tarefas.append((nome, urljoin(self.url_base, href)))
            
            tarefas_unicas = list(dict.fromkeys(tarefas)) 
            print(f"   -> Modelos encontrados para verificação: {[nome for nome, url in tarefas_unicas]}")
            return tarefas_unicas
            
        except requests.exceptions.RequestException as e:
             print(f"   -> ERRO FATAL na Etapa de Descoberta: Não foi possível acessar a página principal. {e}")
             return []

    
    def _processar_pagina_modelo(self, session, nome_modelo, url_pagina):
        """
        LÓGICA DE SCRAPE (Prioridade A): Tenta extrair todos os dados da página do modelo.
        """
        try:
            response_pagina = session.get(url_pagina, timeout=15)
            soup_pagina = BeautifulSoup(response_pagina.content, 'html.parser')
            
            # 1. Encontrar Manual
            link_pdf = soup_pagina.find(
                'a', 
                string=re.compile(r'Ficha técnica', re.IGNORECASE),
                href=re.compile(r'\.pdf', re.IGNORECASE)
            )
            
            if not link_pdf:
                link_pdf = soup_pagina.find(
                    'a', 
                    string=re.compile(r'Catálogo completo', re.IGNORECASE),
                    href=re.compile(r'\.pdf', re.IGNORECASE)
                )

            url_pdf_final = None
            ano_encontrado = datetime.now().year
            
            if link_pdf: 
                url_pdf_final = urljoin(self.url_base, link_pdf['href'])
                match = re.search(r'/(\d{4})/', url_pdf_final)
                ano_encontrado = match.group(1) if match else datetime.now().year
            else:
                print(f"      - (Lógica Scrape) Aviso: Não foi encontrado link de PDF 'Catálogo' ou 'Ficha' na página de '{nome_modelo}'.")


            # 2. Encontrar Imagem Principal
            url_imagem_encontrada = "Não encontrada"
            div_imagem = soup_pagina.find('div', class_='image-car')
            if div_imagem and (img_tag := div_imagem.find('img')) and img_tag.get('src'):
                url_imagem_encontrada = urljoin(self.url_base, img_tag['src'].replace('\\', '/'))
                
            # 3. Encontrar Preço e Imagens Extras
            preco_encontrado_float = None
            outras_imagens = []
            
            first_color_button = soup_pagina.find('button', class_='btn-color')
            if first_color_button:
                
                # Preço
                preco_str_raw = first_color_button.get('data-price')
                if preco_str_raw:
                    try:
                        preco_str_decoded = html.unescape(preco_str_raw)
                        preco_text_only = BeautifulSoup(preco_str_decoded, 'html.parser').get_text()
                        preco_limpo = preco_text_only.replace("R$", "").replace(".", "").replace(",", ".").strip()
                        preco_encontrado_float = float(preco_limpo)
                    except ValueError:
                        preco_encontrado_float = None
                    except Exception as e:
                        print(f"      - (Lógica Scrape) ERRO ao decodificar preço para '{nome_modelo}': {e}")
                        preco_encontrado_float = None
                        
                # Imagens Extras
                img_front_raw = first_color_button.get('data-img-front')
                img_side_raw = first_color_button.get('data-img-side')
                img_back_raw = first_color_button.get('data-img-back')
                
                if img_front_raw:
                    outras_imagens.append(urljoin(self.url_base, img_front_raw.replace('\\', '/')))
                if img_side_raw:
                    outras_imagens.append(urljoin(self.url_base, img_side_raw.replace('\\', '/')))
                if img_back_raw:
                    outras_imagens.append(urljoin(self.url_base, img_back_raw.replace('\\', '/')))

            # 4. Consolidar Imagens
            lista_todas_imagens = []
            if url_imagem_encontrada != "Não encontrada":
                lista_todas_imagens.append(url_imagem_encontrada)
            for img_url in outras_imagens:
                if img_url not in lista_todas_imagens:
                    lista_todas_imagens.append(img_url)

            print(f"      - SUCESSO (Lógica Scrape): Dados processados para '{nome_modelo}'.")
            
            # Retorna o dicionário completo de dados
            return {
                "marca": self.nome_marca, "nome": nome_modelo, "ano": str(ano_encontrado),
                "site": url_pagina, "manual": url_pdf_final, # Manual pode ser None
                "imagens_lista": lista_todas_imagens, 
                "preco_float": preco_encontrado_float 
            }
            
        except requests.exceptions.RequestException as e:
            print(f"      - ERRO (Lógica Scrape) ao processar '{nome_modelo}': {e}")
            return None # Falha completa no scrape da página


    def _etapa_1_tentativa_direta(self, session, nome_modelo):
        """
        LÓGICA DE FALLBACK (Prioridade B): Tenta adivinhar a URL do PDF.
        (A lógica aqui estava correta, sem necessidade de alteração)
        """
        def formatar_nome_para_pdf(nome: str) -> str:
            nome_upper = nome.upper()
            if nome_upper == 'ICAR': 
                return 'ICAR'
            if 'TIGGO 8 PRO PLUG-IN HYBRID' in nome_upper: 
                return 'TIGGO_8_PRO_PHEV' 
            if 'ARRIZO 6 PRO HYBRID MAX DRIVE' in nome_upper:
                return 'ARRIZO_6_PRO_HYBRID_MAXDRIVE' 
            return nome_upper.replace('5X', '5').replace(' ', '_')

        nome_formatado_pdf = formatar_nome_para_pdf(nome_modelo)
        
        for ano in self.anos_desejados:
            url_pdf = urljoin(self.url_base, f"public/pdf/{ano}/FICHA_TECNICA_ONLINE_{nome_formatado_pdf}.pdf")
            try:
                check_response = session.head(url_pdf, timeout=5, allow_redirects=True)
                if check_response.status_code == 200:
                    print(f"      - SUCESSO (Lógica Fallback 1): Manual encontrado para '{nome_modelo}' (Ano: {ano}).")
                    return {
                        "marca": self.nome_marca, "nome": nome_modelo, "ano": ano,
                        "site": "Não aplicável nesta etapa", "manual": url_pdf,
                        "imagens_lista": [], 
                        "preco_float": None  
                    }
            except requests.exceptions.RequestException:
                continue
                
        print(f"      - FALHA (Lógica Fallback 1): Não foi possível adivinhar o PDF para '{nome_modelo}'.")
        return None # Falhou em adivinhar


    def executar_busca(self):
        """
        Método principal que orquestra a nova lógica.
        (A LÓGICA DE VALIDAÇÃO FOI CORRIGIDA)
        """
        print(f"-> Executando a lógica de busca específica da {self.nome_marca}...")
        
        session = requests.Session()
        session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/5.0 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        })
        
        modelos_completos_db = get_modelos_completos_do_db(db_path)

        # --- ETAPA 1: DESCOBERTA ---
        lista_de_tarefas = self._descobrir_modelos_dinamicamente(session)
        if not lista_de_tarefas:
            print("Nenhuma tarefa de descoberta. Encerrando.")
            return

        print("\n--- Iniciando Etapa de Processamento ---")
        
        resultados_finais = []
        
        # --- ETAPA 2: PROCESSAMENTO (Loop) ---
        for nome_modelo, url_pagina in lista_de_tarefas:
            
            if nome_modelo in modelos_completos_db:
                print(f"\nSKIP: Modelo '{nome_modelo}' já está completo no banco de dados.")
                continue

            print(f"\nProcessando modelo: '{nome_modelo}'...")
            
            # Prioridade A: Tenta a lógica de Scrape da Página
            resultado_scrape = self._processar_pagina_modelo(session, nome_modelo, url_pagina)
            
            # --- INÍCIO DA ALTERAÇÃO (Validação do PDF Corrigida) ---
            manual_encontrado = False
            if resultado_scrape and resultado_scrape.get('manual'):
                manual_url = resultado_scrape.get('manual')
                pdf_filename = manual_url.split('/')[-1].upper() 
                
                # Prepara chaves de verificação do nome do modelo
                modelo_upper = nome_modelo.upper()
                
                # Regra 1: O nome base (TIGGO, ARRIZO, ICAR) DEVE estar no nome do PDF
                nome_base = modelo_upper.split(' ')[0] # "TIGGO", "ARRIZO", "ICAR"
                
                if nome_base in pdf_filename:
                    manual_encontrado = True
                
                # Regra 2: Caso especial do iCar (AF-ICAR...)
                elif nome_base == 'ICAR' and 'ICAR' in pdf_filename:
                    manual_encontrado = True
                    
                # Regra 3: Caso especial do T8 PHEV (FICHA_T8_PHEV...)
                elif nome_base == 'TIGGO' and 'T8' in pdf_filename and 'PHEV' in pdf_filename:
                    manual_encontrado = True

                # Regra 4: Caso especial do Arrizo 6 (ARRIZO...MAXDRIVE.pdf)
                elif nome_base == 'ARRIZO' and 'ARRIZO' in pdf_filename and 'MAXDRIVE' in pdf_filename:
                    manual_encontrado = True
                
                # Se nenhuma regra funcionou, o PDF está errado
                if not manual_encontrado:
                    print(f"      - (Scrape) AVISO: PDF encontrado ({pdf_filename}) não corresponde ao modelo '{nome_modelo}'. Ignorando.")
                    resultado_scrape['manual'] = None # Remove o manual incorreto
            # --- FIM DA ALTERAÇÃO ---

            
            # Lógica de Merge/Fallback (sem alteração)
            if manual_encontrado:
                # Sucesso total na Prioridade A
                resultados_finais.append(resultado_scrape)
            else:
                # Prioridade B: Scrape falhou ou foi invalidado, tenta Lógica de Fallback
                print(f"      - (Merge) Scrape não encontrou manual. Tentando Lógica Fallback 1...")
                resultado_fallback = self._etapa_1_tentativa_direta(session, nome_modelo)
                
                if resultado_fallback:
                    # Sucesso no Fallback!
                    resultado_fallback['site'] = url_pagina 
                    
                    if resultado_scrape: 
                        resultado_fallback['imagens_lista'] = resultado_scrape.get('imagens_lista', [])
                        resultado_fallback['preco_float'] = resultado_scrape.get('preco_float', None)
                    
                    resultados_finais.append(resultado_fallback)
                
                elif resultado_scrape:
                    # Falha no Fallback, mas o Scrape achou *algo*
                    print(f"      - (Merge) Fallback falhou. Salvando dados parciais (sem manual) de '{nome_modelo}'.")
                    resultados_finais.append(resultado_scrape)
                else:
                    # Falha total
                    print(f"      - (Merge) Falha total. Nenhum dado encontrado para '{nome_modelo}'.")

        
        # --- ETAPA 3: SALVAR E FAZER PUSH ---
        
        resultados_para_salvar = [
            item for item in resultados_finais 
            if item.get('manual') or (item.get('imagens_lista') and len(item['imagens_lista']) > 0)
        ]

        print(f"\nSalvando {len(resultados_para_salvar)} veículos no banco de dados...")
        
        for item in resultados_para_salvar:
            salvar_veiculo(
                marca=item.get("marca"),
                modelo=item.get("nome"),
                ano=item.get("ano"),
                manual_url=item.get("manual"),
                site_url=item.get("site"),
                imagens=item.get("imagens_lista", []), 
                preco=item.get("preco_float")
            )
        
        print(f"-> Finalizada a busca da {self.nome_marca}. Encontrados/Atualizados {len(resultados_para_salvar)} manuais únicos.\n")
        
        # Commit e push automático
        DB_PATH = r"C:\Users\prisc\OneDrive - tce.mg.gov.br\Projeto_Manuais_Automotivos_IA\data_output\FichasTecnicas.db"
        REPO_PATH = r"C:\Users\prisc\OneDrive - tce.mg.gov.br\Projeto_Manuais_Automotivos_IA"
        git_push_db(DB_PATH, REPO_PATH)            
        
        return resultados_para_salvar

# --- FUNÇÃO PRINCIPAL (Refatorada) ---
def rodar_crawler():
    print("Iniciando o crawler...")
    
    # Instancia e executa a classe
    chery_crawler = CheryRunner()
    chery_crawler.executar_busca()
    
    print("Crawler rodou e salvou dados no banco!")

if __name__ == "__main__":
    criar_tabela()  # garante que a tabela exista
    rodar_crawler()  # roda o crawler e salva no banco