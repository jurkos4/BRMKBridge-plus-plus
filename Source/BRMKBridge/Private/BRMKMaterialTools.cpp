#include "BRMKMaterialTools.h"

#include "Materials/Material.h"
#include "Materials/MaterialInterface.h"
#include "Materials/MaterialInstance.h"
#include "Materials/MaterialExpression.h"
#include "Materials/MaterialExpressionParameter.h"
#include "Materials/MaterialExpressionTextureSampleParameter.h"
#include "Materials/MaterialExpressionConstant.h"
#include "Materials/MaterialExpressionTextureBase.h"
#include "Engine/Texture.h"
#include "UObject/UObjectGlobals.h"

DEFINE_LOG_CATEGORY_STATIC(LogBRMKMaterial, Log, All);

// The enum-to-string helpers go through StaticEnum so the names match what the
// engine itself prints, instead of a hand-kept table that silently rots.
template <typename TEnum>
static FString EnumToString(const TCHAR* EnumName, TEnum Value)
{
	if (const UEnum* Enum = FindObject<UEnum>(ANY_PACKAGE, EnumName, true))
	{
		return Enum->GetNameStringByValue(static_cast<int64>(Value));
	}
	return FString::Printf(TEXT("%d"), static_cast<int32>(Value));
}

FString UBRMKMaterialTools::GetBlendMode(UMaterialInterface* Material)
{
	if (Material == nullptr)
	{
		return FString();
	}
	// The virtual already walks the instance chain and honours
	// BasePropertyOverrides. Reading the UPROPERTY off an instance does not.
	return EnumToString(TEXT("EBlendMode"), Material->GetBlendMode());
}

TArray<FString> UBRMKMaterialTools::GetShadingModels(UMaterialInterface* Material)
{
	TArray<FString> Out;
	if (Material == nullptr)
	{
		return Out;
	}
	const FMaterialShadingModelField Models = Material->GetShadingModels();
	for (int32 i = 0; i < MSM_NUM; ++i)
	{
		const EMaterialShadingModel Model = static_cast<EMaterialShadingModel>(i);
		if (Models.HasShadingModel(Model))
		{
			Out.Add(EnumToString(TEXT("EMaterialShadingModel"), Model));
		}
	}
	return Out;
}

bool UBRMKMaterialTools::IsTwoSided(UMaterialInterface* Material)
{
	return Material != nullptr && Material->IsTwoSided();
}

UMaterial* UBRMKMaterialTools::GetBaseMaterial(UMaterialInterface* Material)
{
	if (Material == nullptr)
	{
		return nullptr;
	}
	return Material->GetBaseMaterial();
}

TArray<UMaterialExpression*> UBRMKMaterialTools::ListExpressions(UMaterialInterface* Material)
{
	TArray<UMaterialExpression*> Out;
	UMaterial* Base = GetBaseMaterial(Material);
	if (Base == nullptr)
	{
		return Out;
	}
	Out.Reserve(Base->Expressions.Num());
	for (UMaterialExpression* Expression : Base->Expressions)
	{
		if (Expression != nullptr)
		{
			Out.Add(Expression);
		}
	}
	return Out;
}

// Parameter name lives on different classes with no common accessor in 4.27,
// so ask each family in turn. GetParameterName exists on the Parameter base and
// on texture sample parameters, which between them cover scalar, vector, static
// switch, static component mask and every texture sampler kind.
static bool ExpressionParameterName(UMaterialExpression* Expression, FName& OutName)
{
	if (UMaterialExpressionParameter* Param = Cast<UMaterialExpressionParameter>(Expression))
	{
		OutName = Param->ParameterName;
		return true;
	}
	if (UMaterialExpressionTextureSampleParameter* Tex =
		Cast<UMaterialExpressionTextureSampleParameter>(Expression))
	{
		OutName = Tex->ParameterName;
		return true;
	}
	return false;
}

UMaterialExpression* UBRMKMaterialTools::FindParameter(UMaterialInterface* Material,
	FName ParameterName)
{
	for (UMaterialExpression* Expression : ListExpressions(Material))
	{
		FName Name;
		if (ExpressionParameterName(Expression, Name) && Name == ParameterName)
		{
			return Expression;
		}
	}
	return nullptr;
}

TArray<UMaterialExpression*> UBRMKMaterialTools::GetExpressionInputs(
	UMaterialExpression* Expression, TArray<FString>& OutInputNames)
{
	TArray<UMaterialExpression*> Out;
	OutInputNames.Reset();
	if (Expression == nullptr)
	{
		return Out;
	}
	const TArray<FExpressionInput*> Inputs = Expression->GetInputs();
	for (int32 i = 0; i < Inputs.Num(); ++i)
	{
		// A disconnected pin keeps its slot: the caller indexes both arrays by
		// pin position, and silently dropping the empty ones would shift every
		// later name onto the wrong input.
		FExpressionInput* Input = Inputs[i];
		Out.Add(Input != nullptr ? Input->Expression : nullptr);

		const FName PinName = Expression->GetInputName(i);
		OutInputNames.Add(PinName.IsNone() ? FString() : PinName.ToString());
	}
	return Out;
}

UMaterialExpression* UBRMKMaterialTools::GetPropertyInput(UMaterialInterface* Material,
	int32 Property)
{
	UMaterial* Base = GetBaseMaterial(Material);
	if (Base == nullptr || Property < 0 || Property >= MP_MAX)
	{
		return nullptr;
	}
	FExpressionInput* Input =
		Base->GetExpressionInputForProperty(static_cast<EMaterialProperty>(Property));
	return Input != nullptr ? Input->Expression : nullptr;
}

FString UBRMKMaterialTools::DescribeExpression(UMaterialExpression* Expression)
{
	if (Expression == nullptr)
	{
		return FString();
	}
	FString Desc = Expression->GetClass()->GetName();
	Desc.RemoveFromStart(TEXT("MaterialExpression"));

	FName ParamName;
	if (ExpressionParameterName(Expression, ParamName) && !ParamName.IsNone())
	{
		Desc += FString::Printf(TEXT("(%s)"), *ParamName.ToString());
	}
	else if (UMaterialExpressionConstant* Constant = Cast<UMaterialExpressionConstant>(Expression))
	{
		Desc += FString::Printf(TEXT("(%g)"), Constant->R);
	}

	if (UMaterialExpressionTextureBase* Tex = Cast<UMaterialExpressionTextureBase>(Expression))
	{
		if (Tex->Texture != nullptr)
		{
			Desc += FString::Printf(TEXT(" tex=%s"), *Tex->Texture->GetName());
		}
	}
	if (!Expression->Desc.IsEmpty())
	{
		Desc += FString::Printf(TEXT(" \"%s\""), *Expression->Desc);
	}
	return Desc;
}

TArray<FString> UBRMKMaterialTools::ListParameters(UMaterialInterface* Material)
{
	TArray<FString> Out;
	for (UMaterialExpression* Expression : ListExpressions(Material))
	{
		FName Name;
		if (!ExpressionParameterName(Expression, Name) || Name.IsNone())
		{
			continue;
		}
		FString Kind = Expression->GetClass()->GetName();
		Kind.RemoveFromStart(TEXT("MaterialExpression"));
		Out.AddUnique(FString::Printf(TEXT("%s|%s"), *Kind, *Name.ToString()));
	}
	Out.Sort();
	return Out;
}
