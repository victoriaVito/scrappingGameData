"""
Mobile Game Releases Query Agent.

Uses data from the database of updates extracted from tracking sites.
"""

import asyncio
import sqlite3
import tkinter as tk
from tkinter import scrolledtext, messagebox
from agent_framework import ChatAgent
from agent_framework.openai import OpenAIChatClient
from openai import AsyncOpenAI
from typing import Annotated
import threading
import subprocess
import tkinter.ttk as ttk

# Configuración de la base de datos
DB_PATH = "v:\\bots\\bot4_scrapping\\db\\game_updates.db"


def search_updates(
    query: Annotated[
        str, "The search query for mobile game updates, releases, or information."
    ],
) -> str:
    """Search the database for mobile game updates and releases based on the query."""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Buscar en title, notes, type, genre
        cursor.execute(
            """
            SELECT title, release_date, type, volume, notes, studio, genre
            FROM updates
            WHERE title LIKE ? OR notes LIKE ? OR type LIKE ? OR genre LIKE ?
            ORDER BY release_date DESC
            LIMIT 20
        """,
            (f"%{query}%", f"%{query}%", f"%{query}%", f"%{query}%"),
        )

        results = cursor.fetchall()
        conn.close()

        if not results:
            return "No relevant updates found for the query."

        response = f"Found {len(results)} relevant updates:\n\n"
        for row in results:
            title, date, update_type, volume, notes, studio, genre = row
            response += f"- {title} ({date}): {update_type}"
            if volume and volume != "0":
                response += f" - {volume} items"
            if notes:
                response += f" - {notes[:100]}..."
            if studio:
                response += f" - Studio: {studio}"
            if genre:
                response += f" - Genre: {genre}"
            response += "\n"

        return response
    except Exception as e:
        return f"Error searching database: {str(e)}"


class QueryAgentApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Mobile Game Releases Query Agent")
        self.root.geometry("800x600")

        # Input field
        self.label = tk.Label(root, text="Enter your question (in English or Spanish):")
        self.label.pack(pady=10)

        self.entry = tk.Entry(root, width=80)
        self.entry.pack(pady=5)

        # Update database button
        self.update_button = tk.Button(
            root, text="Update Database", command=self.update_database
        )
        self.update_button.pack(pady=5)

        # Send button
        self.button = tk.Button(root, text="Ask Agent", command=self.ask_agent)
        self.button.pack(pady=10)

        # Response area
        self.response_label = tk.Label(root, text="Agent Response (in English):")
        self.response_label.pack(pady=5)

        self.response_text = scrolledtext.ScrolledText(
            root, width=90, height=25, wrap=tk.WORD
        )
        self.response_text.pack(pady=10)

        # Progress bar
        self.progress = ttk.Progressbar(
            root, orient="horizontal", length=400, mode="indeterminate"
        )
        self.progress.pack(pady=5)

        # Initialize agent
        self.agent = None
        self.thread = None
        threading.Thread(target=lambda: asyncio.run(self.init_agent())).start()

    async def init_agent(self):
        try:
            # Use GitHub models (requires GitHub token)
            # Note: User must provide their GITHUB_TOKEN
            openai_client = AsyncOpenAI(
                base_url="https://models.github.ai/inference",
                api_key=os.environ.get("GITHUB_TOKEN"),
            )
            chat_client = OpenAIChatClient(
                async_client=openai_client,
                model_id="gpt-4o-mini",  # Or available model
            )

            instructions = """
            You are a helpful agent that answers questions about mobile game releases, updates, and information.
            Use the search_updates tool to find relevant data from tracking websites.
            Always respond in English, even if the question is in Spanish.
            Provide clear, concise answers based on the data available.
            If no data is found, suggest rephrasing the question or note that information may not be available.
            """

            self.agent = ChatAgent(
                chat_client=chat_client,
                name="MobileGamesAgent",
                instructions=instructions,
                tools=[search_updates],
            )

            self.thread = self.agent.get_new_thread()
            self.root.after(
                0,
                lambda: self.response_text.insert(
                    tk.END, "Agent initialized successfully!\n\n"
                ),
            )
        except Exception as e:
            messagebox.showerror("Error", f"Failed to initialize agent: {str(e)}")

    def ask_agent(self):
        question = self.entry.get().strip()
        if not question:
            messagebox.showwarning("Warning", "Please enter a question.")
            return

        if not self.agent:
            messagebox.showerror("Error", "Agent not initialized.")
            return

        self.button.config(state=tk.DISABLED)
        self.response_text.delete(1.0, tk.END)
        self.response_text.insert(tk.END, "Thinking...\n")

        # Run in separate thread
        threading.Thread(target=lambda: asyncio.run(self.run_query(question))).start()

    def _update_response(self, text):
        self.response_text.delete(1.0, tk.END)
        self.response_text.insert(tk.END, text + "\n\n--- End of Response ---")
        self.button.config(state=tk.NORMAL)

    async def run_query(self, question):
        try:
            response_text = ""
            async for chunk in self.agent.run_stream(question, thread=self.thread):
                if chunk.text:
                    response_text += chunk.text

            # Update UI in main thread
            self.root.after(0, lambda: self._update_response(response_text))
        except Exception as e:
            self.root.after(0, lambda: self._update_response(f"Error: {str(e)}"))

    def update_database(self):
        self.update_button.config(state=tk.DISABLED)
        self.progress.start()
        self.response_text.insert(tk.END, "Starting database update...\n")
        threading.Thread(target=self._run_update).start()

    def _run_update(self):
        try:
            # Run scraper
            process = subprocess.Popen(
                ["python", "agent_scraper.py"],
                cwd="v:\\bots\\bot4_scrapping",
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            while True:
                output = process.stdout.readline()
                if output == "" and process.poll() is not None:
                    break
                if output:
                    self.root.after(
                        0, lambda: self.response_text.insert(tk.END, output)
                    )

            process.stdout.close()
            rc = process.poll()
            if rc != 0:
                error = process.stderr.read()
                self.root.after(
                    0, lambda: self._update_status(f"Scraper error: {error}")
                )
                return

            self.root.after(
                0,
                lambda: self.response_text.insert(
                    tk.END, "Scraping completed. Populating database...\n"
                ),
            )

            # Run populate_db
            process2 = subprocess.Popen(
                ["python", "populate_db.py"],
                cwd="v:\\bots\\bot4_scrapping",
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            while True:
                output = process2.stdout.readline()
                if output == "" and process2.poll() is not None:
                    break
                if output:
                    self.root.after(
                        0, lambda: self.response_text.insert(tk.END, output)
                    )

            process2.stdout.close()
            rc2 = process2.poll()
            if rc2 != 0:
                error = process2.stderr.read()
                self.root.after(
                    0, lambda: self._update_status(f"DB populate error: {error}")
                )
                return

            self.root.after(
                0, lambda: self._update_status("Database updated successfully!")
            )
        except Exception as e:
            self.root.after(0, lambda: self._update_status(f"Update error: {str(e)}"))

    def _update_status(self, msg):
        self.response_text.insert(tk.END, msg + "\n")
        self.progress.stop()
        self.update_button.config(state=tk.NORMAL)


if __name__ == "__main__":
    root = tk.Tk()
    app = QueryAgentApp(root)
    root.mainloop()
