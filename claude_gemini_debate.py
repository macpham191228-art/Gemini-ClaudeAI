"""
Claude x Gemini - hai AI trao đổi với nhau rồi đưa ra MỘT kết quả cuối cùng.
Giao diện gọn, dùng tốt trên điện thoại.

Chạy thử trên máy:  pip install -r requirements.txt  ->  streamlit run claude_gemini_debate.py
Dùng trên điện thoại: đưa app lên Streamlit Community Cloud (xem hướng dẫn trong chat).

Cấu hình đọc từ Secrets (khi deploy), biến môi trường, hoặc nhập tay trong mục Cài đặt:
  ANTHROPIC_API_KEY = "sk-ant-..."
  GEMINI_API_KEY    = "..."
  APP_PASSWORD      = "mật-khẩu-bạn-tự-đặt"   # nên đặt để người lạ không dùng hết tiền API của bạn
"""
import os
from concurrent.futures import ThreadPoolExecutor

import anthropic
import streamlit as st
from google import genai
from google.genai import types

AIS = ("Claude", "Gemini")
AVATAR = {"Claude": "🟠", "Gemini": "🔵"}
JUDGE = "Claude"  # bên viết kết quả cuối cùng
SYSTEM = (
    "Bạn đang cùng một AI khác giải quyết một câu hỏi để tìm ra câu trả lời tốt nhất. "
    "Trả lời chính xác, súc tích, bằng ngôn ngữ của người hỏi. "
    "Đừng nịnh: nếu đối phương sai thì nói rõ sai ở đâu, nếu họ đúng thì thừa nhận."
)

st.set_page_config(page_title="Claude × Gemini", page_icon="🤝")
st.title("🤝 Claude × Gemini")
st.caption("Hai AI cùng nghĩ, phản biện nhau, rồi đưa ra một kết quả cuối cùng.")


def secret(name: str) -> str:
    """Đọc cấu hình từ st.secrets hoặc biến môi trường."""
    try:
        return str(st.secrets.get(name, "")) or os.getenv(name, "")
    except Exception:  # chưa có file secrets
        return os.getenv(name, "")


# Cổng mật khẩu (chỉ bật khi có APP_PASSWORD)
password = secret("APP_PASSWORD")
if password and not st.session_state.get("authed"):
    typed = st.text_input("Mật khẩu", type="password")
    if typed == password:
        st.session_state["authed"] = True
        st.rerun()
    elif typed:
        st.error("Sai mật khẩu.")
    st.stop()

with st.expander("⚙️ Cài đặt"):
    anthropic_key = secret("ANTHROPIC_API_KEY") or st.text_input("Anthropic API key", type="password")
    gemini_key = secret("GEMINI_API_KEY") or st.text_input("Gemini API key", type="password")
    claude_model = st.text_input("Model Claude", "claude-sonnet-5-5")
    gemini_model = st.text_input(
        "Model Gemini", "gemini-3.8-flash",
        help="gemini-4-argon mạnh hơn nhưng chỉ dùng được với key Gemini trả phí.",
    )
    rounds = st.slider("Số vòng phản biện tối đa", 1, 3, 1, help="Nhiều vòng thì kỹ hơn nhưng lâu và tốn hơn.")


def call(who: str, prompt: str) -> str:
    """Gửi prompt tới Claude hoặc Gemini, trả về văn bản."""
    if who == "Claude":
        r = anthropic.Anthropic(api_key=anthropic_key).messages.create(
            model=claude_model,
            max_tokens=4096,
            system=SYSTEM,
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(b.text for b in r.content if b.type == "text")
    r = genai.Client(api_key=gemini_key).models.generate_content(
        model=gemini_model,
        contents=prompt,
        config=types.GenerateContentConfig(system_instruction=SYSTEM),
    )
    return r.text or ""


question = st.text_area("Bạn muốn hỏi gì?", height=130, placeholder="Ví dụ: Nên học Python hay JavaScript trước?")

if st.button("🚀 Hỏi", type="primary"):
    if not question.strip():
        st.warning("Hãy nhập câu hỏi trước nhé.")
        st.stop()
    if not (anthropic_key and gemini_key):
        st.error("Thiếu API key. Mở mục Cài đặt để nhập.")
        st.stop()

    st.session_state.pop("result", None)
    try:
        with st.status("Cả hai AI đang suy nghĩ...") as status:
            # Bước 1: cả hai trả lời độc lập (chạy song song)
            with ThreadPoolExecutor() as pool:
                answer = dict(zip(AIS, pool.map(lambda w: call(w, question), AIS)))
            log = [(w, "trả lời ban đầu", answer[w]) for w in AIS]

            # Bước 2: lần lượt đọc câu trả lời của nhau, phản biện rồi sửa lại
            for n in range(1, rounds + 1):
                agreed = []
                for me, other in (("Claude", "Gemini"), ("Gemini", "Claude")):
                    status.update(label=f"Vòng {n}: {me} đang phản hồi {other}...")
                    raw = call(
                        me,
                        f"Câu hỏi gốc:\n{question}\n\n"
                        f"Câu trả lời hiện tại của bạn:\n{answer[me]}\n\n"
                        f"Câu trả lời hiện tại của {other}:\n{answer[other]}\n\n"
                        f"Hãy chỉ ra {other} đúng / sai / thiếu ở đâu, rồi viết lại phiên bản tốt nhất của bạn. "
                        "Dòng đầu tiên chỉ ghi [AGREE] nếu hai bên đã thống nhất, "
                        "hoặc [DISAGREE] nếu vẫn còn bất đồng.",
                    )
                    agreed.append("[AGREE]" in raw[:20])
                    answer[me] = raw.replace("[AGREE]", "").replace("[DISAGREE]", "").strip()
                    log.append((me, f"vòng {n}", answer[me]))
                if all(agreed):
                    break

            # Bước 3: chốt MỘT kết quả cuối cùng
            status.update(label=f"{JUDGE} đang chốt kết quả cuối cùng...")
            transcript = "\n\n".join(f"[{w} - {label}]\n{t}" for w, label, t in log)
            final = call(
                JUDGE,
                f"Câu hỏi gốc:\n{question}\n\nCuộc trao đổi giữa hai AI:\n\n{transcript}\n\n"
                "Hãy viết MỘT câu trả lời cuối cùng, trực tiếp cho người hỏi: chính xác, đầy đủ, dễ hiểu. "
                "Không kể lại cuộc trao đổi, không đưa nhiều phương án để người hỏi tự chọn. "
                "Nếu hai bên bất đồng, hãy tự chọn phương án đúng nhất và nêu ngắn gọn lý do; "
                "nếu vẫn chưa chắc chắn, nói rõ mức độ chưa chắc chắn.",
            )
            status.update(label="Xong!", state="complete")
        st.session_state["result"] = (final, log)
    except Exception as e:
        st.error(f"Có lỗi khi gọi API: {e}")

if "result" in st.session_state:
    final, log = st.session_state["result"]
    st.subheader("✅ Kết quả cuối cùng")
    st.markdown(final)
    with st.expander("Xem hai AI đã trao đổi gì"):
        for who, label, text in log:
            st.markdown(f"**{AVATAR[who]} {who} · {label}**\n\n{text}")
            st.divider()
