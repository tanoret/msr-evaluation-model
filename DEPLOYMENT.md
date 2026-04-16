# MSR Evaluation Model Platform - Deployment Guide

This application supports **two deployment modes** to accommodate different user needs:

## 🌐 Mode 1: Streamlit Cloud (Surrogate Model)

**Best for:** General users, demonstrations, educational purposes, quick evaluations

### Features
- ✅ Runs entirely in the cloud (no installation needed)
- ✅ Uses deterministic branch-library surrogate for neutronics
- ✅ Fast deployment and execution
- ✅ All other features fully functional (kinetics, depletion, chemistry, transients)
- ✅ Generates downloadable OpenMC scripts for offline Monte Carlo runs

### Limitations
- ❌ No real Monte Carlo particle transport simulations
- ⚠️ Neutronics results are from surrogate model, not actual OpenMC

### Deployment Steps

1. Push your code to GitHub
2. Go to [Streamlit Cloud](https://streamlit.io/cloud)
3. Deploy using `requirements.txt` (OpenMC stays commented out)
4. Users will see a warning: "OpenMC is not installed. Using surrogate model."

---

## 🖥️ Mode 2: Local/Docker (Real OpenMC)

**Best for:** Production analysis, research, high-fidelity neutronics simulations

### Features
- ✅ Full OpenMC Monte Carlo particle transport
- ✅ Real neutronics calculations with statistical uncertainty
- ✅ All features from Mode 1 plus actual Monte Carlo
- ✅ Customizable particle counts, batches, convergence criteria

### Local Installation (Conda)

```bash
# 1. Create conda environment with OpenMC
conda create -n msr-openmc python=3.11
conda activate msr-openmc
conda install -c conda-forge openmc

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Run the app
streamlit run Home.py
```

### Docker Deployment

```bash
# Build the Docker image
docker build -t msr-em-platform .

# Run the container
docker run -p 8501:8501 msr-em-platform
```

Then open http://localhost:8501

### Docker Deployment to Cloud

Deploy the Docker container to:
- **Google Cloud Run**: `gcloud run deploy`
- **AWS Fargate/ECS**: Upload to ECR and deploy
- **Azure Container Apps**: Upload to ACR and deploy
- **Hugging Face Spaces**: Use Docker SDK
- **Fly.io**: `fly deploy`

---

## 🔄 How the App Detects OpenMC

The application automatically detects whether OpenMC is available:

```python
def openmc_available() -> bool:
    return importlib.util.find_spec("openmc") is not None
```

### Engine Configuration Options

Users can select in the UI:
1. **`surrogate`** - Always use surrogate (fast, no OpenMC needed)
2. **`openmc_if_available`** - Use OpenMC if installed, otherwise surrogate (default)
3. **`openmc_required`** - Fail if OpenMC not installed (strict mode)

### User Experience

**With OpenMC installed:**
```
Engine used: openmc
k-eff: 1.00234 ±42 pcm statistical
```

**Without OpenMC installed:**
```
Engine used: surrogate_branch_library
⚠️ OpenMC is not installed. The app prepared an OpenMC deck
   and used a deterministic branch-library surrogate for results.
```

---

## 📊 Feature Comparison

| Feature | Streamlit Cloud | Local/Docker with OpenMC |
|---------|----------------|--------------------------|
| Neutronics | Surrogate | Real Monte Carlo |
| Kinetics | ✅ Full | ✅ Full |
| Depletion | ✅ Full | ✅ Full |
| Chemistry | ✅ Full | ✅ Full |
| Transients | ✅ Full | ✅ Full |
| Flux Maps | ✅ Reconstructed | ✅ Real tallies |
| Statistical Uncertainty | Proxy | ✅ Real |
| OpenMC Script Export | ✅ Yes | ✅ Yes |
| Installation Effort | None | Moderate |
| Cost | Free | Hosting costs |

---

## 🚀 Recommended Deployment Strategy

### For Public/Demo App
1. Deploy to **Streamlit Cloud** using `requirements.txt`
2. Add clear messaging about surrogate mode
3. Provide Docker instructions for users who need OpenMC

### For Production/Research
1. Use **Docker** with conda-installed OpenMC
2. Deploy to cloud platform of choice
3. Configure for appropriate compute resources

### Hybrid Approach
1. **Streamlit Cloud**: Free tier for demos and exploration
2. **Documentation**: Guide users to local/Docker installation for production work
3. **Export Feature**: Users can download OpenMC scripts from cloud app to run locally

---

## ❓ FAQ

**Q: Why isn't OpenMC in requirements.txt?**
A: OpenMC is not available on PyPI. It must be installed via conda or built from source.

**Q: Is the surrogate model accurate?**
A: The surrogate provides reasonable estimates for scoping studies but should not be used for licensing or detailed design.

**Q: Can I use both modes?**
A: Yes! Use Streamlit Cloud for quick exploration, then run locally with OpenMC for production analysis.

**Q: How do I know which mode I'm using?**
A: Check the "State point" tab - it shows `engine_used: openmc` or `engine_used: surrogate_branch_library`

---

## 📝 Files Reference

- `requirements.txt` - Streamlit Cloud deployment (no OpenMC)
- `requirements-local.txt` - Local development reference (with OpenMC notes)
- `Dockerfile` - Docker deployment with OpenMC
- `.dockerignore` - Docker build exclusions
- `DEPLOYMENT.md` - This file

---

## 🆘 Support

If you need help:
1. Check which mode you're running: `openmc_available()` returns True/False
2. Review warnings in the "Warnings and execution notes" section
3. For OpenMC installation issues, see: https://docs.openmc.org/en/stable/usersguide/install.html
