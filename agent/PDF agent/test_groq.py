import os
from dotenv import load_dotenv
from groq import Groq

# 1. Charger les variables d'environnement du fichier .env
load_dotenv()

# 2. Initialiser le client Groq
# Le SDK récupère automatiquement la variable GROQ_API_KEY par défaut
client = Groq() 

# 3. Envoyer la requête au modèle (ex: Llama 3.3)
try:
    chat_completion = client.chat.completions.create(
        messages=[
            {
                "role": "user",
                "content": "Explique l'importance des modèles de langage rapides en une phrase.",
            }
        ],
        model="openai/gpt-oss-120b",
    )

    # 4. Afficher la réponse textuelle
    print(chat_completion.choices[0].message.content)

except Exception as e:
    print(f"Une erreur est survenue : {e}")