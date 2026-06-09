import requests
import time
import os

# ==============================
# API 키 여기에 입력
API_KEY = "API키 넣으세요"
# ==============================

BASE_URL = "https://mineru.net/api/v1/agent/parse"
HEADERS = {
    "Content-Type": "application/json",
    "Authorization": f"Bearer {API_KEY}"
}

def pdf_to_markdown(pdf_path: str, output_path: str, page_range: str = None):
    file_name = os.path.basename(pdf_path)
    
    print(f"[1/3] 업로드 URL 요청 중: {file_name} (범위: {page_range})")
    
    body = {
        "file_name": file_name,
        "language": "ch",
        "enable_table": True,
        "enable_formula": False,
        "is_ocr": False
    }
    if page_range:
        body["page_range"] = page_range

    resp = requests.post(f"{BASE_URL}/file", headers=HEADERS, json=body)
    resp.raise_for_status()
    data = resp.json()
    
    task_id  = data["data"]["task_id"]
    file_url = data["data"]["file_url"]
    print(f"    task_id: {task_id}")

    print(f"[2/3] 파일 업로드 중...")
    with open(pdf_path, "rb") as f:
        put_resp = requests.put(file_url, data=f)
    put_resp.raise_for_status()
    print(f"    업로드 완료")

    print(f"[3/3] 변환 대기 중...")
    for attempt in range(60):
        time.sleep(5)
        status_resp = requests.get(f"{BASE_URL}/{task_id}", headers=HEADERS)
        status_resp.raise_for_status()
        status_data = status_resp.json()["data"]
        state = status_data["state"]
        print(f"    ({attempt+1}) 상태: {state}")

        if state == "done":
            markdown_url = status_data["markdown_url"]
            md_content = requests.get(markdown_url).text
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(md_content)
            print(f"    저장 완료: {output_path}")
            return md_content

        elif state == "failed":
            err = status_data.get("err_msg", "알 수 없는 오류")
            raise RuntimeError(f"변환 실패: {err}")

    raise TimeoutError("변환 시간 초과 (5분)")


if __name__ == "__main__":
    # 1~20페이지 변환
    part1 = pdf_to_markdown(
        pdf_path="tax_guide_2026.pdf",
        output_path="tax_guide_part1.md",
        page_range="1-20"
    )

    # 21페이지~ 변환
    part2 = pdf_to_markdown(
        pdf_path="tax_guide_2026.pdf",
        output_path="tax_guide_part2.md",
        page_range="21-21"
    )

    # 두 파일 합치기
    with open("tax_guide_2026.md", "w", encoding="utf-8") as f:
        f.write(part1)
        f.write("\n\n")
        f.write(part2)

    print("\n최종 완료: tax_guide_2026.md")