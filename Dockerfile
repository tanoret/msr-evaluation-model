# Use a conda-based image
FROM continuumio/miniconda3:latest

WORKDIR /app

# Copy your application files
COPY . /app

# Install OpenMC via conda and other dependencies
RUN conda install -c conda-forge openmc && \
    pip install streamlit>=1.33 pydantic>=2.7 PyYAML>=6.0 pandas>=2.2 \
    numpy>=1.26 scipy>=1.12 matplotlib>=3.8 plotly>=5.22

# Expose Streamlit port
EXPOSE 8501

# Run Streamlit
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
