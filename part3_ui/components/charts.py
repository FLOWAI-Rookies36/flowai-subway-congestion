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
import plotly.graph_objects as go

from services.data import congestion_level

FONT = dict(family="Pretendard, sans-serif", color="#c9d0ff", size=13)



def congestion_bar(df, now_hour: int | None = None, height: int = 300, compact: bool = False):
    colors = [congestion_level(v)[1] for v in df["predicted"]]
    fig = go.Figure()
    if not compact:
        fig.add_bar(x=df["hour"], y=df["normal"], name="평소", marker_color="rgba(140,150,210,.28)",
                    hovertemplate="%{x}시 평소 %{y:,.0f}명<extra></extra>")
    fig.add_bar(x=df["hour"], y=df["predicted"], name="행사일 예측", marker_color=colors,
                marker_line_width=0, hovertemplate="%{x}시 예측 %{y:,.0f}명<extra></extra>")
    if now_hour is not None and not compact:
        y = df.loc[df["hour"] == now_hour, "predicted"]
        if not y.empty:
            fig.add_annotation(x=now_hour, y=float(y.iloc[0]), text=f"<b>지금 시간</b><br>{now_hour}시",
                               showarrow=True, arrowhead=0, ay=-48, bgcolor="#ef4444", bordercolor="#ef4444",
                               font=dict(color="white", size=13), borderpad=6)
    fig.update_layout(
        barmode="overlay", bargap=0.35, height=height, showlegend=False,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font=FONT,
        margin=dict(l=4, r=4, t=46 if not compact else 6, b=4),
        xaxis=dict(tickmode="array", tickvals=list(range(0, 24, 3 if not compact else 1)),
                   ticktext=[f"{h}시" for h in range(0, 24, 3 if not compact else 1)], showgrid=False),
        yaxis=dict(showgrid=True, gridcolor="rgba(124,140,255,.12)", showticklabels=not compact, title=None),
    )
    return fig
