import streamlit as st
import streamlit.components.v1 as components

components.iframe(
    "https://app.powerbi.com/reportEmbed?reportId=78a5477e-b6e7-4a6b-8fbd-aa257841d8bc&autoAuth=true&ctid=38ae2f02-5710-4e12-80bb-83600c3fdf1e",
    height=700,
    scrolling=True,
    width=1000,
)