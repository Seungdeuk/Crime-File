"""청취 전용 자료에서는 녹음 설명 대신 시각과 별도 첨부 기록만 제공한다."""
import re


def listening_record(transcript: str, caption: str) -> str:
    stamps = list(dict.fromkeys(re.findall(r"(?<!\d)\d{1,2}:\d{2}", caption)))
    extra = transcript.replace(caption, "", 1).strip()
    return "\n".join(filter(None, [" · ".join(stamps), extra]))
