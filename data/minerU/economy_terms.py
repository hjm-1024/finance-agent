import requests
import time
import os
import math

# ==============================
# API 키 여기에 입력
API_KEY = "API키 넣으세요"
# ==============================

BASE_URL = "https://mineru.net/api/v1/agent/parse"
HEADERS = {
    "Content-Type": "application/json",
    "Authorization": f"Bearer {API_KEY}"
}

def pdf_to_markdown_chunk(pdf_path: str, page_range: str) -> str:
    file_name = os.path.basename(pdf_path)
    
    print(f"  [1] 업로드 URL 요청: {page_range}")
    resp = requests.post(
        f"{BASE_URL}/file",
        headers=HEADERS,
        json={
            "file_name": file_name,
            "language": "ch",
            "enable_table": True,
            "enable_formula": False,
            "is_ocr": False,
            "page_range": page_range
        }
    )
    resp.raise_for_status()
    data = resp.json()
    task_id  = data["data"]["task_id"]
    file_url = data["data"]["file_url"]

    print(f"  [2] 파일 업로드 중...")
    with open(pdf_path, "rb") as f:
        requests.put(file_url, data=f).raise_for_status()

    print(f"  [3] 변환 대기 중...")
    for attempt in range(60):
        time.sleep(5)
        status_data = requests.get(f"{BASE_URL}/{task_id}", headers=HEADERS).json()["data"]
        state = status_data["state"]
        print(f"      ({attempt+1}) 상태: {state}")

        if state == "done":
            md_content = requests.get(status_data["markdown_url"]).text
            return md_content
        elif state == "failed":
            raise RuntimeError(f"변환 실패: {status_data.get('err_msg')}")

    raise TimeoutError("변환 시간 초과")


def convert_large_pdf(pdf_path: str, total_pages: int, chunk_size: int = 20):
    output_path = os.path.splitext(pdf_path)[0] + ".md"
    total_chunks = math.ceil(total_pages / chunk_size)
    all_content = []

    print(f"총 {total_pages}페이지 → {chunk_size}페이지씩 {total_chunks}번 변환 시작\n")

    for i in range(total_chunks):
        start = i * chunk_size + 1
        end   = min((i + 1) * chunk_size, total_pages)
        page_range = f"{start}-{end}"

        print(f"[{i+1}/{total_chunks}] 변환 중: {page_range}페이지")
        
        try:
            content = pdf_to_markdown_chunk(pdf_path, page_range)
            all_content.append(content)
            print(f"  완료!\n")
        except Exception as e:
            print(f"  오류 발생: {e} → 건너뜀\n")
            all_content.append(f"\n\n<!-- 변환 실패: {page_range}페이지 -->\n\n")

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n\n".join(all_content))

    print(f"최종 완료: {output_path}")
    print(f"총 {total_chunks}개 청크 처리됨")


if __name__ == "__main__":
    convert_large_pdf(
        pdf_path="economy_terms_800.pdf",   # ← 변경
        total_pages=428,                     # ← 실제 페이지 수 확인 후 입력
        chunk_size=20
    )