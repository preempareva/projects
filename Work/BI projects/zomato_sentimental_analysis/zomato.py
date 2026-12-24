import pandas as pd
import re
import emoji

# Load your cleaned CSV
df = pd.read_csv("C:/Users/Preem/Documents/Projects/zomato_sentimental_analysis/zomato.csv")

def clean_text(text):
    text = str(text).lower()
    text = emoji.demojize(text)                        # Convert emojis to words
    text = re.sub(r"http\S+|www\S+|https\S+", '', text) # Remove URLs
    text = re.sub(r'@\w+', '', text)                   # Remove mentions
    text = re.sub(r'#', '', text)                      # Remove hash symbols
    text = re.sub(r'[^a-z\s]', '', text)               # Remove numbers & punctuation
    text = re.sub(r'\s+', ' ', text).strip()           # Normalize spaces
    return text

df["clean_tweet"] = df["tweet"].apply(clean_text)

# Save final file for sentiment analysis
df.to_csv("zomato_cleaned.csv", index=False)
