import streamlit as st
import pymysql
from ollama import Client
import logging
import traceback
import re

# Set up logging
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

# Initialize Ollama client for DeepSeek R1:7B
try:
    ollama_client = Client(host='http://localhost:11434')
    logger.info("Ollama client initialized successfully.")
except Exception as e:
    st.error(f"Failed to initialize Ollama client: {e}")
    ollama_client = None

# Function to connect to MySQL database using pymysql
def connect_to_db(host, user, password, database, port):
    try:
        logger.info(f"Attempting to connect to database: {database}@{host}:{port}")
        connection = pymysql.connect(
            host=host,
            user=user,
            password=password,
            database=database,
            port=port,
            cursorclass=pymysql.cursors.DictCursor
        )
        logger.info("Database connection successful.")
        return connection
    except pymysql.Error as err:
        logger.error(f"MySQL connection failed: {err}")
        st.error(f"MySQL connection failed: {err}")
        return None
    except Exception as e:
        logger.error(f"Unexpected error during connection: {e}\n{traceback.format_exc()}")
        st.error(f"Unexpected error during connection: {e}")
        return None

# Function to query DeepSeek R1:7B for SQL generation or response
def get_deepseek_response(prompt):
    if ollama_client is None:
        logger.error("Ollama client not initialized.")
        return "Ollama client not available. Please ensure Ollama is running."
    try:
        logger.info("Sending request to DeepSeek R1:7B.")
        response = ollama_client.generate(
            model="deepseek-r1:7b",
            prompt=prompt,
            options={"temperature": 0.1, "max_tokens": 50}  # Lower temperature for stricter output
        )
        logger.info(f"DeepSeek response received: {response['response']}")
        return response['response'].strip()
    except Exception as e:
        logger.error(f"DeepSeek response failed: {e}\n{traceback.format_exc()}")
        return f"Error generating response: {e}"

# Function to extract SQL query from response
def extract_sql_query(response):
    sql_pattern = r'(?i)(SELECT|INSERT|UPDATE|DELETE|SHOW)\s+.*?;'
    match = re.search(sql_pattern, response)
    if match:
        return match.group(0).strip()
    return response if response.strip().lower().startswith(("select", "insert", "update", "delete", "show")) else None

# Function to execute SQL query and fetch results
def execute_query(connection, query):
    try:
        cursor = connection.cursor()
        cursor.execute(query)
        if query.strip().lower().startswith(("select", "show")):
            results = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]
            return results, columns
        else:
            connection.commit()
            return "Query executed successfully.", None
    except pymysql.Error as err:
        logger.error(f"Query execution failed: {err}")
        return f"Error executing query: {err}", None
    finally:
        cursor.close()

# Streamlit UI
st.set_page_config(page_title="DeepSeek R1 Chatbot with MySQL", layout="wide")
st.title("Chat with MySQL Database using DeepSeek R1:7B")

# Sidebar for database connection details
with st.sidebar:
    st.header("Database Connection")
    db_host = st.text_input("Host", "localhost")
    db_user = st.text_input("Username", "root")
    db_pass = st.text_input("Password", "root", type="password")
    db_name = st.text_input("Database", "contract_documents")
    db_port = st.number_input("Port", min_value=1, max_value=65535, value=3306)
    connect_button = st.button("Connect")

# Session state to store chat history and connection
if 'chat_history' not in st.session_state:
    st.session_state.chat_history = []
if 'db_connection' not in st.session_state:
    st.session_state.db_connection = None
if 'user_input_submitted' not in st.session_state:
    st.session_state.user_input_submitted = False

# Connect to database when button is clicked
if connect_button:
    logger.info("Connect button clicked.")
    try:
        st.session_state.db_connection = connect_to_db(
            host=db_host,
            user=db_user,
            password=db_pass,
            database=db_name,
            port=db_port
        )
        if st.session_state.db_connection:
            st.sidebar.success("Connected to database!")
            st.session_state.user_input_submitted = False
        else:
            st.sidebar.error("Connection failed. Check logs or credentials.")
    except Exception as e:
        logger.error(f"Error in connect button handler: {e}\n{traceback.format_exc()}")
        st.error(f"Error connecting: {e}")

# Chat interface
if st.session_state.db_connection:
    user_input = st.text_input("Ask something about your database:", key="user_input")
    submit_button = st.button("Submit")

    if submit_button and user_input:
        st.session_state.user_input_submitted = True
        st.session_state.chat_history.append({"role": "user", "content": user_input})

        # Strict prompt for SQL-only output
        prompt = f"""
        You are an expert SQL assistant for a MySQL database named 'contract_documents'. 
        For the input: '{user_input}', return ONLY the valid MySQL query (e.g., 'SHOW TABLES;') 
        with NO explanations, NO thoughts, and NO additional text if it’s a query request. 
        If it’s not a query request, return a concise natural language response.
        """
        deepseek_response = get_deepseek_response(prompt)

        # Extract SQL query if needed
        sql_query = extract_sql_query(deepseek_response)
        if not sql_query and deepseek_response.strip().lower().startswith(("select", "insert", "update", "delete", "show")):
            sql_query = deepseek_response

        if sql_query:
            results, columns = execute_query(st.session_state.db_connection, sql_query)
            st.session_state.chat_history.append({"role": "assistant", "content": f"SQL Query: {sql_query}"})
            if columns:
                st.session_state.chat_history.append({"role": "assistant", "content": "Results:"})
                if isinstance(results, list) and results and isinstance(results[0], dict):
                    st.table(results)
                else:
                    st.table({columns[0]: [row[0] for row in results]})
            else:
                st.session_state.chat_history.append({"role": "assistant", "content": results or "No tables found."})
        else:
            st.session_state.chat_history.append({"role": "assistant", "content": deepseek_response})

    # Display chat history
    for message in st.session_state.chat_history:
        if message["role"] == "user":
            st.write(f"**You:** {message['content']}")
        else:
            st.write(f"**Bot:** {message['content']}")
else:
    st.warning("Please connect to the database from the sidebar.")

# Cleanup on app close
def on_close():
    if st.session_state.db_connection:
        st.session_state.db_connection.close()
        logger.info("Database connection closed.")

import atexit
atexit.register(on_close)