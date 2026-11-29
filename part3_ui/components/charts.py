"""
[Part 3] 시간대별 혼잡도 그래프  —  C2 가 채우는 곳 (Plotly)  (지금은 화면 배치 확인용 기본 그래프)

▶ 이 파일에서 할 일
  congestion_bar() 안쪽을 자유롭게 바꾸면 된다. 아래 세 가지만 지키면 화면 코드는 수정할 필요 없다.
    1) 함수 이름 · 인자 유지: congestion_bar(df, now_hour=None, height=300, compact=False)
       df 열: hour(0~23) · normal(평소) · predicted(예측)  ← services/data.py load_ridership() 결과
    2) plotly go.Figure 를 반환
    3) 배경 투명 유지 (paper_bgcolor / plot_bgcolor = rgba(0,0,0,0)) → 흰 카드 디자인 위에 그대로 얹힘
    ※ FONT 상수도 지우지 말 것 (혼잡도 예측 화면이 가져다 씀)

▶ 화면 어디에 나오나
  compact=False  홈 '시간대별 혼잡도 예측' 박스 (now_hour 에 '지금 시간' 표시), 혼잡도 예측 화면 그래프
  compact=True   챗봇 답변 아래 미니 그래프 (12~21시만, 축 글자 최소)
  막대 색은 services/data.py 의 congestion_level() (혼잡 단계 기준) 을 따른다.
"""
"""
[C2] 시간대별 혼잡도 그래프

- 평소 이용객과 예측 이용객 비교
- 혼잡 단계별 막대 색상 적용
- 평소 대비 증가량 및 증가율 표시
- 현재 시간 및 최대 혼잡 시간 표시
- 말풍선 겹침 완화
- 혼잡 단계별 기준선 표시
- 챗봇 전용 미니 그래프 지원
- 빈 데이터 및 결측값 처리
"""

import pandas as pd
import numpy as np
import plotly.graph_objects as go

from services.data import congestion_level, LEVELS


# 그래프 공통 글꼴
FONT = dict(
    family="Pretendard, sans-serif",
    color="#1f2a37",
    size=13
)


def congestion_bar(
    df,
    now_hour: int | None = None,
    height: int = 300,
    compact: bool = False
):

    fig = go.Figure()

    # ==========================================
    # 1. 데이터 확인 및 정리
    # ==========================================

    required_columns = ["hour", "normal", "predicted"]

    if df is None or not all(
        col in df.columns for col in required_columns
    ):
        df = pd.DataFrame(columns=required_columns)
    else:
        df = df.copy()

    # 숫자형 데이터로 변환
    for col in required_columns:
        df[col] = pd.to_numeric(
            df[col],
            errors="coerce"
        )

    # 무한대 및 결측값 제거
    df = df.replace([np.inf, -np.inf], np.nan)
    df = df.dropna(subset=required_columns)

    # 잘못된 시간 및 이용객 데이터 제거
    df = df[
        df["hour"].between(0, 23)
        & (df["hour"] % 1 == 0)
        & (df["normal"] >= 0)
        & (df["predicted"] >= 0)
    ]

    df = df.sort_values("hour").reset_index(drop=True)

    # 챗봇 미니 그래프 시간대
    if compact:
        df = df[df["hour"].between(12, 21)]

    df = df.copy()

    # 데이터가 없는 경우
    if df.empty:

        fig.add_annotation(
            text="표시할 혼잡도 데이터가 없습니다.",
            x=0.5,
            y=0.5,
            xref="paper",
            yref="paper",
            showarrow=False,
            font=FONT
        )

        fig.update_layout(
            height=height,
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            xaxis=dict(visible=False),
            yaxis=dict(visible=False)
        )

        return fig

    # ==========================================
    # 2. 혼잡 단계 및 색상 계산
    # ==========================================

    df["level"] = df["predicted"].apply(
        lambda v: congestion_level(v)[0]
    )

    df["color"] = df["predicted"].apply(
        lambda v: congestion_level(v)[1]
    )

    # ==========================================
    # 3. 평소 대비 증가량 및 증가율 계산
    # ==========================================

    df["increase"] = (
        df["predicted"] - df["normal"]
    )

    df["increase_rate"] = (
        df["increase"]
        / df["normal"].replace(0, np.nan)
        * 100
    )

    # 평소 이용객이 0명인 경우 증가율 계산 불가
    df["rate_text"] = df["increase_rate"].apply(
        lambda v: f"{v:+.1f}%"
        if pd.notna(v)
        else "계산 불가"
    )

    # ==========================================
    # 4. 평소 이용객 막대그래프
    # ==========================================

    if not compact:

        fig.add_bar(
            x=df["hour"],
            y=df["normal"],
            name="평소",
            marker_color="#94a3b8",
            marker_line_width=0,

            hovertemplate=(
                "<b>%{x}시</b><br>"
                "평소 이용객: %{y:,.0f}명"
                "<extra></extra>"
            )
        )

    # ==========================================
    # 5. 예측 이용객 막대그래프
    # ==========================================

    fig.add_bar(
        x=df["hour"],
        y=df["predicted"],
        name="예측",
        marker_color=df["color"].tolist(),
        marker_line_width=0,

        customdata=df[
            ["level", "normal", "increase", "rate_text"]
        ].to_numpy(),

        hovertemplate=(
            "<b>%{x}시 · %{customdata[0]}</b><br>"
            "평소 이용객: %{customdata[1]:,.0f}명<br>"
            "예측 이용객: %{y:,.0f}명<br>"
            "증가량: %{customdata[2]:+,.0f}명<br>"
            "증가율: %{customdata[3]}"
            "<extra></extra>"
        )
    )

    # ==========================================
    # 6. 최대 혼잡 시간 계산
    # ==========================================

    peak = df.loc[df["predicted"].idxmax()]

    peak_hour = int(peak["hour"])
    peak_value = float(peak["predicted"])

    # 최대 혼잡 말풍선 기본 위치
    peak_ax = 0
    peak_ay = -45

    # 현재 시간과 최대 혼잡 시간이 가까운 경우
    # 말풍선을 좌우로 이동하여 겹침 완화
    if (
        now_hour is not None
        and abs(now_hour - peak_hour) <= 2
    ):

        if now_hour < peak_hour:
            peak_ax = 110

        elif now_hour > peak_hour:
            peak_ax = -110

        else:
            peak_ax = 110 if peak_hour < 12 else -110

    # 그래프 양 끝에서는 말풍선을 안쪽으로 이동
    if peak_hour <= 2:
        peak_ax = 110

    elif peak_hour >= 21:
        peak_ax = -110

    # ==========================================
    # 7. 최대 혼잡 시간 표시
    # ==========================================

    if not compact and peak_value > 0:

        fig.add_annotation(
            x=peak_hour,
            y=peak_value,

            text=f"<b>최대 혼잡</b><br>{peak_hour}시",

            showarrow=True,
            arrowhead=2,
            arrowcolor="#ef4444",
            arrowwidth=2,

            ax=peak_ax,
            ay=peak_ay,

            font=dict(
                color="white",
                size=15
            ),

            bgcolor="#ef4444",
            bordercolor="#ef4444",
            borderwidth=1,
            borderpad=6
        )

    # ==========================================
    # 8. 현재 시간 표시
    # ==========================================

    if now_hour is not None and not compact:

        if now_hour in df["hour"].values:

            # 현재 시간 세로 점선
            fig.add_vline(
                x=now_hour,
                line_width=2,
                line_dash="dot",
                line_color="#2563eb"
            )

            # 현재 시간 말풍선
            fig.add_annotation(
                x=now_hour,
                y=1,
                yref="paper",

                text=f"<b>현재 {now_hour}시</b>",

                showarrow=False,
                yanchor="bottom",

                font=dict(
                    color="white",
                    size=15
                ),

                bgcolor="#2563eb",
                bordercolor="#2563eb",
                borderpad=6
            )

    # ==========================================
    # 9. X축 시간대 설정
    # ==========================================

    if compact:
        hours = list(range(12, 22))

    else:
        hours = list(range(0, 24, 3))

    # 그래프 최대 이용객 수
    max_value = max(
        df["normal"].max(),
        df["predicted"].max()
    )

    # 말풍선 표시를 위한 상단 여유 공간
    y_max = max(
        max_value * (1.15 if compact else 1.4),
        1
    )

    # ==========================================
    # 10. 혼잡 단계별 기준선 추가
    # ==========================================

    if not compact:

        for i in range(len(LEVELS) - 1):

            # 현재 혼잡 단계의 상한값
            _, limit, _ = LEVELS[i]

            # 다음 혼잡 단계의 이름과 색상
            next_level, _, next_color = LEVELS[i + 1]

            # 그래프 범위 안에 있는 기준선만 표시
            if limit <= y_max:

                fig.add_hline(
                    y=limit,
                    line_dash="dot",
                    line_width=1.5,
                    line_color=next_color,
                    opacity=0.7,
                    layer="below"
                )

    # ==========================================
    # 11. 그래프 디자인 설정
    # ==========================================

    fig.update_layout(

        # 평소 / 예측 막대를 나란히 표시
        barmode="group",
        bargap=0.25,
        bargroupgap=0.1,

        height=height,

        # 챗봇에서는 범례 숨김
        showlegend=not compact,

        legend=dict(
            orientation="h",
            x=0,
            y=1.02,
            yanchor="bottom"
        ),

        # 기존 대시보드 디자인 유지
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",

        font=FONT,

        margin=dict(
            l=10,
            r=10,
            t=65 if not compact else 6,
            b=10
        ),

        hovermode="closest",

        # 마우스 오버 디자인
        hoverlabel=dict(
            bgcolor="#1f2937",
            bordercolor="#1f2937",

            font=dict(
                color="#ffffff",
                size=12
            )
        ),

        # X축 설정
        xaxis=dict(
            tickmode="array",
            tickvals=hours,
            ticktext=[f"{h}시" for h in hours],

            showgrid=False,
            title=None,
            fixedrange=True,
            automargin=True
        ),

        # Y축 설정
        yaxis=dict(
            showgrid=True,
            gridcolor="#e5e7eb",

            showticklabels=not compact,

            title=None if compact else "이용객 수(명)",

            tickformat=",.0f",

            range=[0, y_max],

            fixedrange=True,
            automargin=True,
            zeroline=False
        )
    )

    return fig