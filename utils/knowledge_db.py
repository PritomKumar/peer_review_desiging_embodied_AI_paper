from openai import OpenAI
import requests
from bs4 import BeautifulSoup
import re
import os
from urllib.parse import urlparse, urljoin
import hashlib
import time
import json
import pickle
from typing import List, Dict, Any, Set
import numpy as np
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain.embeddings import OpenAIEmbeddings
from langchain.vectorstores import FAISS
import logging

API_KEY="YOUR API KEY HERE"

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("crawler.log"),
        logging.StreamHandler()
    ]
)

class WebCrawler:
    def __init__(
        self, 
        start_urls: List[str],
        embedding_model_name: str = "text-embedding-ada-002",
        openai_api_key: str = None,
        db_directory: str = "faiss_index",
        max_depth: int = 2,
        max_pages: int = 100,
        chunk_size: int = 1000,
        chunk_overlap: int = 200,
        rate_limit: float = 1.0 
    ):
        self.start_urls = start_urls
        self.visited_urls: Set[str] = set()
        self.max_depth = max_depth
        self.max_pages = max_pages
        self.rate_limit = rate_limit
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.db_directory = db_directory
        
        # Initialize text splitter
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            length_function=len,
        )
        
        # Initialize embedding model
        if openai_api_key:
            os.environ["OPENAI_API_KEY"] = openai_api_key
        
        self.embeddings = OpenAIEmbeddings(model=embedding_model_name)
        
        # Initialize or load vector store
        self.faiss_index_path = os.path.join(db_directory, "faiss.faiss")
        self.metadata_path = os.path.join(db_directory, "faiss.faiss")
        
        os.makedirs(db_directory, exist_ok=True)
        
        if os.path.exists(self.faiss_index_path) and os.path.exists(self.metadata_path):
            logging.info(f"Loading existing FAISS index from {self.faiss_index_path}")
            self.vector_db = FAISS.load_local(
                folder_path=db_directory,
                embeddings=self.embeddings,
                index_name="faiss",
                allow_dangerous_deserialization=True
            )
        else:
            logging.info(f"Creating new FAISS index at {self.faiss_index_path}")
            # Initialize with empty set, will be populated during crawling
            self.vector_db = FAISS.from_texts(
                texts=["Initialization document"],
                embedding=self.embeddings,
                metadatas=[{"source": "initialization"}]
            )
            self._save_vector_db()
    
    def _save_vector_db(self):
        """Save the FAISS index to disk."""
        self.vector_db.save_local(self.db_directory, "faiss")
        logging.info(f"Saved FAISS index to {self.faiss_index_path}")
    
    def is_valid_url(self, url: str) -> bool:
        """Check if URL is valid and should be crawled."""
        try:
            parsed = urlparse(url)
            # Check if URL is absolute and uses http or https
            if not parsed.netloc or parsed.scheme not in ('http', 'https'):
                return False
            
            # Skip URLs that end with certain file extensions
            skip_extensions = ['.pdf', '.jpg', '.jpeg', '.png', '.gif', '.zip', '.doc', '.docx']
            if any(url.lower().endswith(ext) for ext in skip_extensions):
                return False
                
            return True
        except:
            return False
    
    def get_domain(self, url: str) -> str:
        """Extract domain from URL."""
        parsed = urlparse(url)
        return parsed.netloc
    
    def get_normalized_url(self, url: str) -> str:
        """Normalize URL by removing fragments and some query parameters."""
        parsed = urlparse(url)
        return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
    
    def extract_text_from_html(self, html_content: str) -> str:
        """Extract clean text from HTML content."""
        soup = BeautifulSoup(html_content, 'html.parser')
        
        # Remove script and style elements
        for script in soup(["script", "style", "nav", "footer", "header"]):
            script.extract()
        
        # Get text
        text = soup.get_text(separator=' ', strip=True)
        
        # Remove extra whitespace
        text = re.sub(r'\s+', ' ', text).strip()
        
        return text
    
    def extract_links(self, url: str, html_content: str) -> List[str]:
        """Extract links from HTML content."""
        soup = BeautifulSoup(html_content, 'html.parser')
        links = []
        
        for link in soup.find_all('a', href=True):
            href = link['href']
            if href and href != '#' and not href.startswith('javascript:'):
                # Convert relative URL to absolute URL
                absolute_url = urljoin(url, href)
                if self.is_valid_url(absolute_url):
                    links.append(absolute_url)
        
        return links
    
    def fetch_url(self, url: str) -> Dict[str, Any]:
        """Fetch URL and return content and links."""
        try:
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
            }
            response = requests.get(url, headers=headers, timeout=10)
            response.raise_for_status()
            
            html_content = response.text
            text_content = self.extract_text_from_html(html_content)
            links = self.extract_links(url, html_content)
            
            return {
                'url': url,
                'text': text_content,
                'links': links,
                'status': 'success'
            }
        except Exception as e:
            logging.error(f"Error fetching {url}: {str(e)}")
            return {
                'url': url,
                'text': '',
                'links': [],
                'status': 'error',
                'error': str(e)
            }
    
    def generate_document_id(self, url: str, chunk_index: int) -> str:
        """Generate a unique document ID for a URL and chunk index."""
        return hashlib.md5(f"{url}_{chunk_index}".encode()).hexdigest()
    
    def add_to_vector_db(self, url: str, text: str) -> bool:
        """Split text into chunks and add to vector database."""
        if not text:
            return False
        
        try:
            # Split text into chunks
            chunks = self.text_splitter.split_text(text)
            
            if not chunks:
                return False
            
            # Add metadata to each chunk
            metadatas = [
                {
                    'source': url,
                    'chunk_index': i,
                    'chunk_count': len(chunks),
                    'crawled_at': time.time(),
                    'id': self.generate_document_id(url, i)
                } for i in range(len(chunks))
            ]
            
            # Add to FAISS index
            self.vector_db.add_texts(texts=chunks, metadatas=metadatas)
            logging.info(f"Added {len(chunks)} chunks from {url} to FAISS index")
            
            # Save to disk periodically
            self._save_vector_db()
            
            return True
        except Exception as e:
            logging.error(f"Error adding {url} to vector database: {str(e)}")
            return False
    
    def crawl(self) -> None:
        """Crawl websites starting from start_urls."""
        queue = [(url, 0) for url in self.start_urls]  # (url, depth)
        pages_crawled = 0
        
        while queue and pages_crawled < self.max_pages:
            url, depth = queue.pop(0)
            normalized_url = self.get_normalized_url(url)
            
            if normalized_url in self.visited_urls:
                continue
                
            logging.info(f"Crawling {url} (depth: {depth})")
            self.visited_urls.add(normalized_url)
            
            # Fetch URL content
            result = self.fetch_url(url)
            
            if result['status'] == 'success':
                # Add content to vector database
                if self.add_to_vector_db(url, result['text']):
                    pages_crawled += 1
                    logging.info(f"Progress: {pages_crawled}/{self.max_pages} pages crawled")
                
                # Add links to queue if depth is not exceeded
                if depth < self.max_depth:
                    for link in result['links']:
                        normalized_link = self.get_normalized_url(link)
                        if normalized_link not in self.visited_urls:
                            queue.append((link, depth + 1))
            
            # Respect rate limit
            time.sleep(self.rate_limit)
            
        logging.info(f"Crawling complete. Crawled {pages_crawled} pages.")
        # Final save
        self._save_vector_db()


def crawl_and_save_to_rag(
    start_urls: List[str],
    openai_api_key: str = None,
    db_directory: str = "faiss_index",
    max_depth: int = 2,
    max_pages: int = 100
) -> FAISS:
    """
    Crawl internet data starting from given URLs and save to FAISS vector database for RAG.
    
    Args:
        start_urls: List of URLs to start crawling from
        openai_api_key: OpenAI API key for embeddings
        db_directory: Directory to store the vector database
        max_depth: Maximum depth to crawl
        max_pages: Maximum number of pages to crawl
        
    Returns:
        FAISS: The vector database instance
    """
    # Initialize crawler
    crawler = WebCrawler(
        start_urls=start_urls,
        openai_api_key=openai_api_key,
        db_directory=db_directory,
        max_depth=max_depth,
        max_pages=max_pages
    )
    
    # Start crawling
    crawler.crawl()
    
    logging.info(f"Data has been crawled and saved to FAISS vector database at {db_directory}")
    return crawler.vector_db


# Example of how to use the RAG system for retrieval
def query_rag_system(
    query: str,
    vector_db: FAISS,
    k: int = 3
) -> List[Dict]:
    # Perform similarity search
    docs = vector_db.similarity_search(query, k=k)
    
    results = []
    for doc in docs:
        results.append({
            "content": doc.page_content,
            "metadata": doc.metadata
        })
    
    return results

def suggest_urls_for_persona(client: OpenAI, persona: str, num_urls: int = 3) -> List[str]:

    # Prompt to instruct GPT-4 to generate URLs
    prompt = (
        f"You are provied persona of the agent. Based on the following persona, suggest {num_urls} URLs that are "
        "that can be used to crawl knowledege for that persona:\n\n"
        "Please provide only the URLs in a list format, one URL per line. Provide only the URLs, don't provide any other text."
        f"Persona:\n{persona}\n\n"
    )

    try:
        # Call OpenAI GPT-4 API
        response = client.chat.completions.create(
            model="gpt-4o-search-preview",
            web_search_options={},
            messages=[
                {"role": "system", "content": "You are a helpful assistant that suggests relevant URLs."},
                {"role": "user", "content": prompt}
            ]
        )

        # Extract URLs from the response
        urls = response.choices[0].message.content.strip().split("\n")
        return urls[:num_urls]
    except Exception as e:
        logging.error(f"Error suggesting URLs: {str(e)}")
        return []


# Example usage
if __name__ == "__main__":
    # Example URLs to crawl
    persona = """
    An interviewer for front-end developer position at Google
    """
    client = OpenAI(api_key=API_KEY)

    urls = suggest_urls_for_persona(client, persona, num_urls=10)
    print("Suggested URLs:")
    for url in urls:
        print(url)
    
    # Crawl and save to vector database
    vector_db = crawl_and_save_to_rag(
        start_urls=urls,
        openai_api_key=API_KEY,
        max_depth=0,
        max_pages=10
    )
    
    # Example query to test the system
    results = query_rag_system("Now I will ask you technical question related front-end", vector_db, k=5)
    
    for i, result in enumerate(results):
        print(f"Result {i+1}:")
        print(f"Source: {result['metadata']['source']}")
        print(f"Content: {result['content'][:200]}...")
        print("-" * 80)