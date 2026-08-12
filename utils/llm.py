from openai import OpenAI
import base64
from mimetypes import guess_type
import os
from typing import List
from pydantic import BaseModel, Field
from langchain.vectorstores import FAISS
from langchain.embeddings import OpenAIEmbeddings
import json



API_KEY="YOUR API KEY HERE"


def local_image_to_data_url(image_path):
    # Guess the MIME type of the image based on the file extensionfdsf
    mime_type, _ = guess_type(image_path)
    if mime_type is None:
        mime_type = "application/octet-stream"  # Default MIME type if none is found

    # Read and encode the image file
    with open(image_path, "rb") as image_file:
        base64_encoded_data = base64.b64encode(image_file.read()).decode("utf-8")

    # Construct the data URL
    return f"data:{mime_type};base64,{base64_encoded_data}"


def create_content(images_path):
    content = []
    for image_path in images_path:
        data = {
            "type": "image_url",
            "image_url": {
                "url": "{}".format(local_image_to_data_url(image_path)),
                "detail": "low",
            },
        }
        content.append(data)
    return content


def describe_images(images_path, system_prompt):
    client = OpenAI(api_key=API_KEY)

    content = create_content(images_path)

    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "{}".format(system_prompt)},
            {"role": "user", "content": content},
        ],
    )

    return response.choices[0].message.content


def generate(content, system_prompt):
    client = OpenAI(api_key=API_KEY)

    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": f"{system_prompt}"},
            {"role": "user", "content": content},
        ],
    )

    return response.choices[0].message.content


def generate_4o(content, system_prompt):
    client = OpenAI(api_key=API_KEY)

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": f"{system_prompt}"},
            {"role": "user", "content": content},
        ],
    )

    return response.choices[0].message.content


def generate_response(client: OpenAI, content, system_prompt):
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": f"{system_prompt}"},
            {"role": "user", "content": content},
        ],
    )

    return response.choices[0].message.content


def query_faiss_index(vector_db, query, top_k: int = 3):
    # Perform similarity search
    docs_and_scores = vector_db.similarity_search_with_score(query, k=top_k)

    # Extract the content of the documents
    knowledge = [doc.page_content for doc, _ in docs_and_scores]
    return knowledge


def generate_response_rag(content, system_prompt):
    # Retrieve knowledge from FAISS index
    os.environ["OPENAI_API_KEY"] = API_KEY
    client = OpenAI(api_key=API_KEY)
    embeddings = OpenAIEmbeddings(model="text-embedding-ada-002")
    vector_db = FAISS.load_local(
        "faiss_index",
        embeddings,
        index_name="faiss",
        allow_dangerous_deserialization=True,
    )

    # Retrieve knowledge from the FAISS vector database
    knowledge = query_faiss_index(vector_db, content)
    knowledge_text = "\n".join(knowledge)

    # Combine the retrieved knowledge with the system prompt
    enhanced_system_prompt = f"{system_prompt}\n\nRelevant Knowledge:\n{knowledge_text}"

    # Generate the response
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": enhanced_system_prompt},
            {"role": "user", "content": content},
        ],
    )

    return response.choices[0].message.content


# if __name__ == "__main__":
#     from prompts import bfi_system_prompt

#     content = "You are a passionate math teacher who loves to explain complex concepts in simple terms. You have a deep understanding of mathematics and enjoy helping students overcome their challenges. Your teaching style is engaging and interactive, making learning enjoyable for everyone."
#     system_prompt = bfi_system_prompt
#     response = generate_bfi_response(content, system_prompt)
#     print(response)
