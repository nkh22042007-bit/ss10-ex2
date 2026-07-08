from fastapi import FastAPI, HTTPException, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, Column, String, Integer, ForeignKey
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session

# 1. Cấu hình Cơ sở dữ liệu
DATABASE_URL = "mysql+pymysql://user:password@localhost:3306/crm_database"

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# 2. Định nghĩa Mô hình Dữ liệu (SQLAlchemy Models)
class CustomerModel(Base):
    __tablename__ = "customers"
    
    id = Column(Integer, primary_key=True)
    name = Column(String(255))


class MembershipModel(Base):
    __tablename__ = "memberships"
    
    id = Column(Integer, primary_key=True)
    card_number = Column(String(50), unique=True)
    customer_id = Column(Integer, ForeignKey("customers.id"))  # Liên kết khóa ngoại


# Dependency quản lý vòng đời Session
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()  # Giải phóng session trong khối finally theo yêu cầu


# 3. Định nghĩa Khung dữ liệu Request/Response (Pydantic Schemas)
class MembershipCreateRequest(BaseModel):
    customer_id: int = Field(..., description="ID của khách hàng đăng ký VIP")
    card_number: str = Field(..., min_length=1, max_length=50, description="Mã số thẻ thành viên")

class APIResponse(BaseModel):
    status: str
    message: str
    data: dict | None = None


# 4. Khởi tạo Ứng dụng FastAPI
app = FastAPI(title="Membership Registration API")


@app.post("/memberships", status_code=status.HTTP_201_CREATED, response_model=APIResponse)
def create_membership(payload: MembershipCreateRequest, db: Session = Depends(get_db)):
    try:
        # --- BƯỚC 1: KIỂM TRA KHÁCH HÀNG (CUSTOMER_ID) ---
        # Sử dụng lệnh SELECT qua .first() để xác thực thực tế trước khi xử lý
        customer_exists = db.query(CustomerModel).filter(CustomerModel.id == payload.customer_id).first()
        
        if not customer_exists:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Khách hàng không tồn tại trên hệ thống."
            )

        # --- BƯỚC 2: KIỂM TRA TRÙNG MÃ THẺ (CARD_NUMBER) ---
        # Sử dụng lệnh SELECT qua .first() để kiểm tra trùng lặp dữ liệu
        card_exists = db.query(MembershipModel).filter(MembershipModel.card_number == payload.card_number).first()
        
        if card_exists:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Mã số thẻ thành viên này đã được sử dụng."
            )

        # --- BƯỚC 3: THỰC HIỆN INSERT KHI DỮ LIỆU ĐÃ AN TOÀN ---
        new_membership = MembershipModel(
            customer_id=payload.customer_id,
            card_number=payload.card_number
        )
        
        db.add(new_membership)
        db.commit()      # Đẩy transaction xuống MySQL an toàn
        db.refresh(new_membership)    # Làm tươi để lấy ID tự tăng của thẻ vừa tạo

        # Đồng bộ cấu trúc dữ liệu phản hồi thành công
        return APIResponse(
            status="success",
            message="Đăng ký thẻ thành viên VIP thành công.",
            data={
                "id": new_membership.id,
                "customer_id": new_membership.customer_id,
                "card_number": new_membership.card_number
            }
        )

    except HTTPException as http_ex:
        # Giữ nguyên các lỗi nghiệp vụ (404, 400) chủ động trả về cấu trúc chuẩn cho Client
        raise http_ex
        
    except Exception as e:
        # Rollback ngay lập tức nếu có bất kỳ lỗi không mong muốn nào từ Database nhằm bảo vệ toàn vẹn dữ liệu
        db.rollback()
        # Bẫy toàn bộ lỗi hệ thống ngầm, không lộ Stack Trace ra môi trường Production
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Đã xảy ra lỗi hệ thống nghiêm trọng. Vui lòng thử lại sau."
        )