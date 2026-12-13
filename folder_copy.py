import os
import shutil
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk


class DriveTreeCopierApp:
    def __init__(self, root):
        self.root = root
        self.root.title("C: 드라이브 폴더 트리 선택 복사기 (원본 속성 유지)")
        self.root.geometry("680x620")
        self.root.minsize(600, 550)

        self.dest_dir = None
        self.checked_paths = set()  # 체크된 Path 객체 집합
        self.node_to_path = {}  # {tree_item_id: Path}

        self._setup_ui()
        self._init_drive_tree("C:\\")

    def _setup_ui(self):
        # 1. C: 드라이브 트리 탐색 영역
        frame_tree = tk.LabelFrame(
            self.root,
            text="1. C: 드라이브에서 복사할 폴더 체크 (더블클릭 또는 ▶ 클릭으로 하위 폴더 열기)",
            padx=10,
            pady=8,
        )
        frame_tree.pack(fill="both", expand=True, padx=15, pady=(15, 5))

        # 상단 제어 버튼
        btn_bar = tk.Frame(frame_tree)
        btn_bar.pack(fill="x", pady=(0, 5))
        tk.Button(
            btn_bar,
            text="선택 모두 해제",
            command=self.uncheck_all,
            width=12,
        ).pack(side="left")
        tk.Label(
            btn_bar,
            text="※ 체크박스를 클릭하여 여러 폴더를 자유롭게 선택하세요.",
            fg="#555555",
        ).pack(side="left", padx=10)

        # Treeview + 스크롤바
        tree_container = tk.Frame(frame_tree)
        tree_container.pack(fill="both", expand=True)

        self.tree = ttk.Treeview(tree_container, selectmode="browse")
        self.tree.heading("#0", text="C:\\ 폴더 구조", anchor="w")

        vsb = ttk.Scrollbar(
            tree_container, orient="vertical", command=self.tree.yview
        )
        hsb = ttk.Scrollbar(
            tree_container, orient="horizontal", command=self.tree.xview
        )
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")

        tree_container.grid_rowconfigure(0, weight=1)
        tree_container.grid_columnconfigure(0, weight=1)

        # 이벤트 바인딩
        self.tree.bind("<<TreeviewOpen>>", self._on_tree_open)
        self.tree.bind("<Button-1>", self._on_tree_click)

        # 2. 선택된 폴더 요약 영역
        frame_selected = tk.LabelFrame(
            self.root, text="2. 선택된 원본 폴더 목록", padx=10, pady=5
        )
        frame_selected.pack(fill="x", padx=15, pady=5)

        self.txt_selected = tk.Text(
            frame_selected, height=4, state="disabled", bg="#F8F9FA"
        )
        self.txt_selected.pack(fill="x")

        # 3. 대상 폴더 선택 영역
        frame_dest = tk.LabelFrame(
            self.root, text="3. 복사될 대상 폴더 선택", padx=10, pady=8
        )
        frame_dest.pack(fill="x", padx=15, pady=5)

        self.lbl_dest = tk.Label(
            frame_dest, text="선택된 폴더 없음", fg="gray", anchor="w"
        )
        self.lbl_dest.pack(side="left", fill="x", expand=True)

        btn_dest = tk.Button(
            frame_dest, text="폴더 찾기", command=self.select_dest_folder, width=10
        )
        btn_dest.pack(side="right")

        # 4. 복사 실행 버튼
        frame_bottom = tk.Frame(self.root, padx=15, pady=10)
        frame_bottom.pack(fill="x")

        btn_run = tk.Button(
            frame_bottom,
            text="선택한 폴더 구조 그대로 복사 시작",
            command=self.start_copy,
            bg="#0078D7",
            fg="white",
            font=("맑은 고딕", 10, "bold"),
            height=2,
        )
        btn_run.pack(fill="x")

    def _init_drive_tree(self, root_drive: str):
        drive_path = Path(root_drive)
        if not drive_path.exists():
            messagebox.showerror("오류", f"{root_drive} 경로를 찾을 수 없습니다.")
            return

        root_node = self.tree.insert(
            "", "end", text=f"☐ {root_drive}", open=True
        )
        self.node_to_path[root_node] = drive_path
        self._populate_children(root_node, drive_path)

    def _populate_children(self, parent_node, parent_path: Path):
        # 기존 더미 노드 제거
        for child in self.tree.get_children(parent_node):
            self.tree.delete(child)

        try:
            subdirs = sorted(
                [p for p in parent_path.iterdir() if p.is_dir()],
                key=lambda x: x.name.lower(),
            )
        except PermissionError:
            return

        for subdir in subdirs:
            # 시스템 숨김 폴더 등 접근 제한 폴더 예외 처리
            try:
                is_checked = subdir in self.checked_paths
                prefix = "☑" if is_checked else "☐"
                node = self.tree.insert(
                    parent_node, "end", text=f"{prefix} 📁 {subdir.name}"
                )
                self.node_to_path[node] = subdir

                # 하위 폴더가 있는지 확인 후 더미 자식 노드 추가 (화살표 표시용)
                if self._has_subfolders(subdir):
                    self.tree.insert(node, "end", text="loading...")
            except PermissionError:
                continue

    def _has_subfolders(self, folder_path: Path) -> bool:
        try:
            for item in folder_path.iterdir():
                if item.is_dir():
                    return True
        except (PermissionError, OSError):
            return False
        return False

    def _on_tree_open(self, event):
        node = self.tree.focus()
        if node in self.node_to_path:
            self._populate_children(node, self.node_to_path[node])

    def _on_tree_click(self, event):
        region = self.tree.identify("region", event.x, event.y)
        if region != "tree":
            return

        node = self.tree.identify_row(event.y)
        if not node or node not in self.node_to_path:
            return

        # 텍스트 시작 위치(체크박스 영역) 근처를 클릭했을 때만 체크 토글
        element = self.tree.identify_element(event.x, event.y)
        if element == "text":
            path = self.node_to_path[node]
            if path == Path("C:\\"):
                messagebox.showwarning(
                    "주의", "C:\\ 드라이브 루트 전체는 선택할 수 없습니다."
                )
                return

            if path in self.checked_paths:
                self.checked_paths.remove(path)
                self.tree.item(node, text=f"☐ 📁 {path.name}")
            else:
                self.checked_paths.add(path)
                self.tree.item(node, text=f"☑ 📁 {path.name}")

            self._update_selected_display()

    def uncheck_all(self):
        self.checked_paths.clear()
        for node, path in self.node_to_path.items():
            if path != Path("C:\\"):
                self.tree.item(node, text=f"☐ 📁 {path.name}")
        self._update_selected_display()

    def _update_selected_display(self):
        self.txt_selected.config(state="normal")
        self.txt_selected.delete("1.0", tk.END)
        for p in sorted(self.checked_paths):
            self.txt_selected.insert(tk.END, f"{p}\n")
        self.txt_selected.config(state="disabled")

    def select_dest_folder(self):
        selected = filedialog.askdirectory(
            title="파일이 복사될 대상 폴더를 선택하세요"
        )
        if not selected:
            return

        self.dest_dir = Path(selected)
        self.lbl_dest.config(text=str(self.dest_dir), fg="black")

    def start_copy(self):
        if not self.checked_paths:
            messagebox.showwarning("경고", "복사할 원본 폴더를 하나 이상 체크하세요.")
            return

        if not self.dest_dir:
            messagebox.showwarning("경고", "복사될 대상 폴더를 선택하세요.")
            return

        # 상위 폴더와 하위 폴더가 동시에 체크된 경우 중복 복사 방지
        sorted_paths = sorted(self.checked_paths, key=lambda p: len(p.parts))
        final_targets = []
        for p in sorted_paths:
            if not any(parent in final_targets for parent in p.parents):
                final_targets.append(p)

        try:
            for src_path in final_targets:
                # 무한 재귀 복사 방지
                if self.dest_dir == src_path or src_path in self.dest_dir.parents:
                    messagebox.showerror(
                        "오류",
                        f"대상 폴더가 원본 폴더({src_path})의 내부에 있어 복사할 수 없습니다.",
                    )
                    return

                # 대상 폴더에 원본 폴더명 그대로 생성 및 하위 구조/속성 전체 복사
                target = self.dest_dir / src_path.name
                shutil.copytree(src_path, target, dirs_exist_ok=True)

            messagebox.showinfo(
                "완료",
                f"총 {len(final_targets)}개 폴더의 구조 및 원본 속성 복사가 완료되었습니다!",
            )

        except Exception as e:
            messagebox.showerror("복사 중 오류 발생", str(e))


if __name__ == "__main__":
    root = tk.Tk()
    app = DriveTreeCopierApp(root)
    root.mainloop()
