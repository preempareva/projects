import google.generativeai as genai
genai.configure(api_key="AIzaSyAvAitO-N8ufifTzDq1K88-W7CCV4Cxf3o")
for m in genai.list_models():
    print(m.name)