"""
Prompt Management Dialog for Vato AI Agent
Tüm sistem promptlarını görüntülemek ve düzenlemek için diyalog penceresi
"""
import tkinter as tk
import customtkinter as ctk
from core.prompt_manager import PromptManager, PromptConfig
from ui.themed_toplevel import ThemedToplevel

class PromptDialog(ThemedToplevel):
    def __init__(self, parent, prompt_manager: PromptManager, on_save_callback=None):
        super().__init__(parent, title="Prompt Management", width=900, height=700)
        
        self.parent = parent
        self.prompt_manager = prompt_manager
        self.on_save_callback = on_save_callback
        
        # Dialog ayarları
        self.title("Prompt Management")
        
        # Arama ve UI state
        self.search_var = tk.StringVar()
        self.selected_prompt = None
        self.prompt_textboxes = {}
        self.prompt_checkboxes = {}
        
        self.setup_ui()
        self.load_prompts()
        
        # Center dialog
        self.bind("<Escape>", lambda e: self.destroy())
        self.show_modal(parent)
    
    def center_dialog(self):
        """Dialog'u ekrana ortalar"""
        self.center_on_parent(self.parent)
    
    def setup_ui(self):
        """Arayüzü kurar"""
        container = self.content_frame
        # Configure grid
        container.grid_columnconfigure(0, weight=1)
        container.grid_rowconfigure(2, weight=1)
        
        # Search and filter frame
        search_frame = ctk.CTkFrame(container)
        search_frame.grid(row=1, column=0, sticky="ew", padx=10, pady=5)
        search_frame.grid_columnconfigure(0, weight=1)
        
        # Search bar
        self.search_entry = ctk.CTkEntry(search_frame, placeholder_text="Search prompts...", 
                                        textvariable=self.search_var)
        self.search_entry.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
        self.search_entry.bind("<KeyRelease>", self.on_search)
        
        # Category filter
        self.category_var = tk.StringVar(value="All Categories")
        self.category_menu = ctk.CTkOptionMenu(search_frame, variable=self.category_var, 
                                            values=["All Categories"] + self.prompt_manager.categories,
                                            command=self.on_category_filter)
        self.category_menu.grid(row=0, column=1, padx=(10, 20), pady=10)
        
        # Main content frame with two panels
        main_frame = ctk.CTkFrame(container)
        main_frame.grid(row=2, column=0, sticky="nsew", padx=10, pady=5)
        main_frame.grid_columnconfigure(0, weight=1)
        main_frame.grid_rowconfigure(0, weight=1)
        
        # Left panel - Prompt list
        left_panel = ctk.CTkFrame(main_frame, border_width=0)
        left_panel.grid(row=0, column=0, sticky="nsew", padx=(5, 2), pady=5)
        left_panel.grid_columnconfigure(0, weight=1)
        left_panel.grid_rowconfigure(1, weight=1)
        
        # Prompt list header
        list_header = ctk.CTkFrame(left_panel, border_width=0)
        list_header.grid(row=0, column=0, sticky="ew", padx=5, pady=5)
        
        list_title = ctk.CTkLabel(list_header, text="Available Prompts", 
                                 font=ctk.CTkFont(size=14, weight="bold"))
        list_title.pack(side="left", padx=10, pady=5)
        
        # Prompt list scrollable frame
        self.prompt_canvas = tk.Canvas(left_panel, bg="#212121", highlightthickness=0, bd=0)
        self.prompt_scrollbar = ctk.CTkScrollbar(left_panel, orientation="vertical", command=self.prompt_canvas.yview, width=16)
        self.prompt_list_frame = ctk.CTkFrame(self.prompt_canvas, border_width=0)
        
        self.prompt_list_frame.bind(
            "<Configure>",
            lambda e: self.prompt_canvas.configure(scrollregion=self.prompt_canvas.bbox("all"))
        )
        
        self.prompt_canvas.create_window((0, 0), window=self.prompt_list_frame, anchor="nw")
        self.prompt_canvas.configure(yscrollcommand=self.prompt_scrollbar.set)
        
        self.prompt_canvas.grid(row=1, column=0, sticky="nsew", padx=5, pady=5)
        self.prompt_scrollbar.grid(row=1, column=1, sticky="ns", pady=5)
        
        # Bind mouse wheel
        self.prompt_canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.prompt_list_frame.bind("<MouseWheel>", self._on_mousewheel)
        
        # Right panel - Prompt editor
        right_panel = ctk.CTkFrame(main_frame)
        right_panel.grid(row=0, column=1, sticky="nsew", padx=(2, 5), pady=5)
        right_panel.grid_columnconfigure(0, weight=1)
        right_panel.grid_rowconfigure(2, weight=1)
        
        # Editor header
        editor_header = ctk.CTkFrame(right_panel)
        editor_header.grid(row=0, column=0, sticky="ew", padx=5, pady=5)
        
        self.editor_title = ctk.CTkLabel(editor_header, text="Select a prompt to edit", 
                                        font=ctk.CTkFont(size=14, weight="bold"))
        self.editor_title.pack(side="left", padx=10, pady=5)
        
        # Prompt info frame
        info_frame = ctk.CTkFrame(right_panel)
        info_frame.grid(row=1, column=0, sticky="ew", padx=5, pady=5)
        info_frame.grid_columnconfigure(1, weight=1)
        
        # Prompt name
        ctk.CTkLabel(info_frame, text="Name:").grid(row=0, column=0, sticky="w", padx=10, pady=5)
        self.name_label = ctk.CTkLabel(info_frame, text="", font=ctk.CTkFont(weight="bold"))
        self.name_label.grid(row=0, column=1, sticky="w", padx=10, pady=5)
        
        # Prompt category
        ctk.CTkLabel(info_frame, text="Category:").grid(row=1, column=0, sticky="w", padx=10, pady=5)
        self.category_label = ctk.CTkLabel(info_frame, text="", text_color="gray")
        self.category_label.grid(row=1, column=1, sticky="w", padx=10, pady=5)
        
        # Active checkbox
        self.active_var = tk.BooleanVar()
        self.active_checkbox = ctk.CTkCheckBox(info_frame, text="Active", variable=self.active_var,
                                             command=self.toggle_active)
        self.active_checkbox.grid(row=0, column=2, sticky="e", padx=10, pady=5)
        
        # Prompt content editor
        self.content_textbox = ctk.CTkTextbox(right_panel, font=("Consolas", 11))
        self.content_textbox.grid(row=2, column=0, sticky="nsew", padx=5, pady=5)
        self.content_textbox.bind("<KeyRelease>", self.on_content_change)
        
        # Button frame
        button_frame = ctk.CTkFrame(container)
        button_frame.grid(row=3, column=0, sticky="ew", padx=10, pady=(0, 10))
        button_frame.grid_columnconfigure(2, weight=1)
        
        # Reset button
        reset_btn = ctk.CTkButton(button_frame, text="Reset to all default", command=self.reset_all_to_defaults,
                                 width=120, fg_color="#666666", hover_color="#555555")
        reset_btn.grid(row=0, column=0, padx=10, pady=10)
        
        # Cancel button
        cancel_btn = ctk.CTkButton(button_frame, text="Cancel", command=self.destroy,
                                 width=80, fg_color="#666666", hover_color="#555555")
        cancel_btn.grid(row=0, column=1, padx=10, pady=10)
        
        # Save button
        save_btn = ctk.CTkButton(button_frame, text="Save", command=self.save_and_close,
                               width=80, fg_color="#10a37f", hover_color="#0e8a6b")
        save_btn.grid(row=0, column=3, padx=10, pady=10)
        
        # Configure main frame weights
        main_frame.grid_columnconfigure(0, weight=1)
        main_frame.grid_columnconfigure(1, weight=2)
    
    def _on_mousewheel(self, event):
        """Mouse wheel scrolling"""
        self.prompt_canvas.yview_scroll(int(-1*(event.delta/120)), "units")
    
    def load_prompts(self):
        """Promptları yükler ve gösterir"""
        # Clear existing widgets
        for widget in self.prompt_list_frame.winfo_children():
            widget.destroy()
        
        self.prompt_checkboxes.clear()
        self.display_prompts()
    
    def display_prompts(self, prompts=None):
        """Promptları gösterir"""
        if prompts is None:
            prompts = list(self.prompt_manager.get_all_prompts().values())
        
        row = 0
        
        for prompt in prompts:
            # Prompt frame
            prompt_frame = ctk.CTkFrame(self.prompt_list_frame)
            prompt_frame.grid(row=row, column=0, sticky="ew", padx=5, pady=2)
            prompt_frame.grid_columnconfigure(1, weight=1)
            
            # Active checkbox
            active_var = tk.BooleanVar(value=prompt.is_active)
            active_checkbox = ctk.CTkCheckBox(prompt_frame, text="", variable=active_var,
                                           command=lambda p=prompt, v=active_var: self.toggle_prompt_active(p, v))
            active_checkbox.grid(row=0, column=0, padx=10, pady=5)
            self.prompt_checkboxes[prompt.name] = active_var
            
            # Prompt info
            info_frame = ctk.CTkFrame(prompt_frame, fg_color="transparent")
            info_frame.grid(row=0, column=1, sticky="ew", padx=5, pady=5)
            info_frame.grid_columnconfigure(0, weight=1)
            
            # Prompt name
            name_label = ctk.CTkLabel(info_frame, text=prompt.name, 
                                    font=ctk.CTkFont(size=12, weight="bold"))
            name_label.grid(row=0, column=0, sticky="w")
            
            # Prompt description
            desc_label = ctk.CTkLabel(info_frame, text=prompt.description, 
                                    font=ctk.CTkFont(size=10), text_color="gray")
            desc_label.grid(row=1, column=0, sticky="w")
            
            # Category tag
            category_label = ctk.CTkLabel(info_frame, text=f"[{prompt.category}]", 
                                        font=ctk.CTkFont(size=9), text_color="#4ec9b0")
            category_label.grid(row=0, column=1, sticky="e", padx=10)
            
            # Click to edit
            prompt_frame.bind("<Button-1>", lambda e, p=prompt: self.select_prompt(p))
            info_frame.bind("<Button-1>", lambda e, p=prompt: self.select_prompt(p))
            name_label.bind("<Button-1>", lambda e, p=prompt: self.select_prompt(p))
            desc_label.bind("<Button-1>", lambda e, p=prompt: self.select_prompt(p))
            
            # Change cursor on hover
            prompt_frame.bind("<Enter>", lambda e: e.widget.configure(cursor="hand2"))
            prompt_frame.bind("<Leave>", lambda e: e.widget.configure(cursor=""))
            
            row += 1
        
        # Update scroll region
        self.prompt_list_frame.update_idletasks()
        self.prompt_canvas.configure(scrollregion=self.prompt_canvas.bbox("all"))
    
    def select_prompt(self, prompt: PromptConfig):
        """Prompt seçer ve editörde gösterir"""
        self.selected_prompt = prompt
        
        # Update editor header
        self.editor_title.configure(text=f"Editing: {prompt.name}")
        
        # Update info labels
        self.name_label.configure(text=prompt.name)
        self.category_label.configure(text=prompt.category)
        
        # Update active checkbox
        self.active_var.set(prompt.is_active)
        
        # Update content textbox
        self.content_textbox.delete("1.0", tk.END)
        self.content_textbox.insert("1.0", prompt.content)
        
        # Enable/disable based on editability
        self.content_textbox.configure(state="normal" if prompt.is_editable else "disabled")
    
    def on_content_change(self, event=None):
        """İçerik değiştiğinde"""
        if self.selected_prompt and self.selected_prompt.is_editable:
            new_content = self.content_textbox.get("1.0", tk.END).strip()
            self.selected_prompt.content = new_content
    
    def toggle_active(self):
        """Prompt aktif/pasif durumunu değiştirir"""
        if self.selected_prompt:
            self.selected_prompt.is_active = self.active_var.get()
            # Update list checkbox
            if self.selected_prompt.name in self.prompt_checkboxes:
                self.prompt_checkboxes[self.selected_prompt.name].set(self.active_var.get())
    
    def toggle_prompt_active(self, prompt: PromptConfig, var: tk.BooleanVar):
        """Prompt aktif/pasif durumunu listeden değiştirir"""
        prompt.is_active = var.get()
        
        # Eğer bu seçili prompt ise editörü de güncelle
        if self.selected_prompt == prompt:
            self.active_var.set(var.get())
    
    def on_search(self, event=None):
        """Arama yapar"""
        query = self.search_var.get().strip()
        
        if not query:
            self.display_prompts()
        else:
            filtered_prompts = self.prompt_manager.search_prompts(query)
            self.display_prompts(filtered_prompts)
    
    def on_category_filter(self, category):
        """Kategori filtresi uygular"""
        if category == "All Categories":
            self.display_prompts()
        else:
            filtered_prompts = self.prompt_manager.get_prompts_by_category(category)
            self.display_prompts(filtered_prompts)
    
    def reset_to_defaults(self):
        """Seçili prompt'u varsayılana sıfırlar"""
        if self.selected_prompt:
            # Yeniden varsayılanları yükle
            original_manager = PromptManager(load_saved_config=False)
            default_prompt = original_manager.get_prompt(self.selected_prompt.name)
            
            if default_prompt:
                self.selected_prompt.content = default_prompt.content
                self.selected_prompt.is_active = default_prompt.is_active
                
                # Editörü güncelle
                self.select_prompt(self.selected_prompt)

    def reset_all_to_defaults(self):
        from tkinter import messagebox
        try:
            result = messagebox.askyesno(
                "Reset Prompts",
                "This will reset all prompt settings to defaults.\n\nThis action cannot be undone.\n\nDo you want to continue?",
                icon="warning",
            )
        except Exception:
            result = False

        if not result:
            return

        try:
            self.prompt_manager.clear_saved_config(remove_legacy=True)
        except Exception:
            pass

        try:
            self.prompt_manager.reset_to_defaults()
        except Exception:
            self.prompt_manager = PromptManager()

        try:
            self.prompt_manager.save_config()
        except Exception:
            pass

        try:
            self.search_var.set("")
        except Exception:
            pass
        try:
            self.category_var.set("All Categories")
        except Exception:
            pass
        try:
            self.category_menu.configure(values=["All Categories"] + self.prompt_manager.categories)
        except Exception:
            pass

        self.selected_prompt = None
        self.load_prompts()
    
    def save_and_close(self):
        """Ayarları kaydeder ve dialog'u kapatır"""
        # Prompt manager'daki değişiklikleri kaydet
        self.prompt_manager.save_config()
        
        # Callback çağır
        if self.on_save_callback:
            self.on_save_callback()
        
        # Dialog'u kapat
        self.destroy()
