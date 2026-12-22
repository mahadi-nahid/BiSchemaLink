import os
import tiktoken
from openai import OpenAI
import google.generativeai as genai
import time
# ---------------------------------------------------------------

os.environ["GOOGLE_API_KEY"] = "YOUR_API_KEY_HERE"
#
# os.environ["GOOGLE_API_KEY"] = "YOUR_API_KEY_HERE"

genai.configure(api_key=os.environ['GOOGLE_API_KEY'])


# -------------- ----------------------------- ---------------------- ----------------- ---------------- --------
# --------- OpenAI --------------
# API_KEY = 'YOUR_API_KEY_HERE'

# Davood
# API_KEY = 'YOUR_API_KEY_HERE'
#
# os.environ['OPENAI_API_KEY'] = API_KEY
# # openai.api_key = os.getenv("OPENAI_API_KEY")
#
# client = OpenAI( api_key=API_KEY)
#

# ---------- openrouter --------------
#
client = OpenAI(
  base_url="https://openrouter.ai/api/v1",
  api_key="YOUR_API_KEY_HERE",
)

# --------- deepseek ------------ --------
# client = OpenAI(api_key="YOUR_API_KEY_HERE", base_url="https://api.deepseek.com")

# ---------- ----------- --------------- ------------------------ -------------------------- ------------------
# model="gpt-3.5-turbo-0125"
# model="gpt-4-turbo"
# model = "gpt-4o"
# model = "gpt-4o-mini"
# model="o1-mini"
# model="o1"

# model =  "deepseek/deepseek-chat:free"
# model = "deepseek-chat" #deepseek api
# model = "google/gemini-2.0-flash-exp:free"
# model = "qwen/qwq-32b:free"
# model = "qwen/qwen-2.5-7b-instruct:free"
model = "qwen/qwen-2.5-7b-instruct"


def get_completion_openrouter(prompt, model=model, temperature=0.3, n=1, max_tokens = 2000):

    print("model: ", model)

    completion = client.chat.completions.create(
        extra_headers={
            "HTTP-Referer": "<YOUR_SITE_URL>",  # Optional. Site URL for rankings on openrouter.ai.
            "X-Title": "<YOUR_SITE_NAME>",  # Optional. Site title for rankings on openrouter.ai.
        },
        extra_body={},
        model=model,
        temperature=temperature,
        n=n,
        stream=False,
        max_tokens=max_tokens,
        top_p=1.0,
        response_format={"type": "json_object"},
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ]

    )
    print(completion.choices[0].message.content)

    return completion.choices[0].message.content

def get_completion(prompt, model=model, temparature=0.3, n=1, max_tokens = 5000):

    messages = [{"role": "user", "content": prompt}]

    # print("model: ", model)

    if  model=="o1-mini":
        response = client.chat.completions.create(
            model=model,
            messages=messages
        )
    else:
        try:
            print("---> getCompletion: ", model)
            response = client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=temparature,
                n=n,
                stream=False,
                max_tokens=max_tokens,
                top_p=1.0,
                frequency_penalty=0.0,
                presence_penalty=0.0,
                response_format={"type": "json_object"}
                # stop=[""]
            )

            if response and response.choices:
                return response.choices[0].message.content
            else:
                print("⚠️ No response or empty choices returned.")
                return None
        except Exception as e:
            print("❌ LLM call failed:", e)
            return None


    # print(response)
    # if response and response.choices:
    #     return response.choices[0].message.content
    # else:
    #     print("⚠️ Warning: No response or empty choices.")
    #     return None

    # return response.choices[0].message.content

# --------- -------- ---------- --------- --------- ------------- --------------------- ------------- -------------
def get_completion_gemmini(prompt, temparature=0.3, max_tokens = 5000):
    print("gemini")
    # Create the model
    # See https://ai.google.dev/api/python/google/generativeai/GenerativeModel
    generation_config = {
        "temperature": temparature,
        "top_p": 0.95,
        "top_k": 64,
        "max_output_tokens": max_tokens,
        "stop_sequences": [";"],
        # "response_mime_type": "text/plain",
        "response_mime_type": "application/json"
    }

    model = genai.GenerativeModel(
        # model_name="gemini-1.5-flash",
        model_name="gemini-2.0-flash",
        generation_config=generation_config,
        # safety_settings = Adjust safety settings
        # See https://ai.google.dev/gemini-api/docs/safety-settings
    )

    chat_session = model.start_chat(
        history=[
        ]
    )

    try:
        response = chat_session.send_message(prompt)

    except genai.types.StopCandidateException as e:
        print("Gemini refused to generate a response:", e)
        return None
    # print("LLM Response: ", response.text)
    return  response.text

# -------------------- --------------- ---

def call_llm(prompt, temparature=0.3, model_type="gpt"):

    response = ""

    if model_type == "gpt" or model_type == "openrouter":
        time.sleep(4)
        response = get_completion(prompt, temparature=temparature)
        print("call llm")
        # response = get_completion_openrouter(prompt, temparature=temparature)
        print("response:", response)

    elif model_type == "gemini":
        time.sleep(4)
        response = get_completion_gemmini(prompt, temparature=temparature)
    else:
        print("Error at call_llm: Model not specified.\n")
    return response

# ------------- --------------- -----------
