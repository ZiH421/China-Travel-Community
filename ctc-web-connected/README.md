# China Travel Community 后端（阶段 1–2）

启动后打开 http://localhost:8000 使用网页。审核与录入地点需先注册，再运行 make_admin。

    docker compose up -d
    pip install -r requirements.txt
    export DATABASE_URL=postgresql://postgres:dev-only@localhost:5432/ctc
    python -m scripts.migrate
    uvicorn app.main:app --reload      # 接口文档 http://localhost:8000/docs
    python -m pytest                   # 会写入测试数据，只对开发库运行
    python -m scripts.make_admin you@example.com   # 先注册，再提升为超级管理员

地点坐标按 WGS84 录入。阶段 2 未包含：图片上传、评价、举报接口、路线规划。

未包含：邮箱/短信验证码、找回密码、按 IP 限流、HTTPS 与部署配置、联系方式加密的写入逻辑。
dev-only 密码仅限本机开发。
