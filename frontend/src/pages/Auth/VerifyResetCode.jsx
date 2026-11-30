import { Link, useNavigate } from "react-router";
import styles from "./auth.module.css";
import { useState } from "react";
import { Dumbbell } from "lucide-react";
import GuestThemeSwitch from "../../component/GuestThemeSwitch/GuestThemeSwitch";


function VerifyResetCode() {
  const [code, setCode] = useState("")
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(false)

  const navigate = useNavigate()

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    const email = sessionStorage.getItem("resetEmail");
    try {
      const response = await fetch(`${(process.env.REACT_APP_API_URL || "http://localhost:8888").replace(/\/+$/, "")}/auth/verify-reset-code`,{
          method: "POST",
          headers: {"Content-Type": "application/json",},
          body: JSON.stringify({ email, code, }),
        }
      );
  
      const data = await response.json();
  
      if (!response.ok) {
        setError(data.detail || "Unable to verify");
        return;
      }
      sessionStorage.setItem("resetToken", data.reset_token);
      navigate("/reset-password");
  
    } catch (error) {
      setError("Unable to connect to the server.");
    } finally {
      setLoading(false);
    }
  };
    return (
      <div className={styles["login-page"]}>
        <GuestThemeSwitch />
        <div className={styles["login-layout"]}>
          {/* Left blue section */}
          <section className={styles["hero-panel"]}>
            <div className={styles["home-logo"]}>
              <Link to ="/">
                  <Dumbbell size={45} color="white" strokeWidth={2} />
                  <span>Fitness Dashboard</span>
              </Link>
            </div>
            <div className={styles["hero-content"]}>
              <p>STEP 2 OF 3</p>
              <h1>VERIFY YOUR CODE.</h1>
              <div>
                <p>Enter the 6-digit verification code we sent to your email.</p>
                <p>The code will expire in 10 minutes</p>
              </div>
              {/* Progress */}
              <div className={styles["progress"]}>
                <div></div>
                <div className={styles["progress-active"]}></div>
                <div></div>
              </div>
            </div>
          </section>
  
          {/* Right section */}
          <section className={styles["form-panel"]}>
            <div className={styles["card"]}>
              <h2>Check Mailbox</h2>
    
              <p className={styles["subtitle"]}>
                We've sent a six-digit verification code to your inbox
              </p>
  
              <form onSubmit={handleSubmit}>
                <label htmlFor="code">Verification Code</label>
                <input
                  id="code"
                  type="text"
                  inputMode="numeric"
                  maxLength="6"
                  placeholder="Enter 6-digit code"
                  value = {code}
                  onChange={(e) => setCode(e.target.value)}
                />
                <div className={styles["error"]}>{error}</div>
                <button type="submit">Verify Code</button>
              </form>
  
              <div className={styles["form-links"]}>
                <Link to="/forgot-password">Use a different email</Link>
              </div>
            </div>
          </section>
        </div>
      </div>
    );
  }
  
  export default VerifyResetCode;
  